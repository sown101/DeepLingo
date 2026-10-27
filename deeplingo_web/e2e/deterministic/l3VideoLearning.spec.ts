import { expect, test } from "@playwright/test";

// Only deterministic, synthetic Auth/API/Live responses. Browser capture/playback use Chromium's fake mic.
test.use({permissions:["microphone"],launchOptions:{args:[
  "--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream","--autoplay-policy=no-user-gesture-required",
]}});
const ITEM="11111111-1111-4111-8111-111111111111", VIDEO="22222222-2222-4222-8222-222222222222";
const LO="33333333-3333-4333-8333-333333333333", CONCEPT="44444444-4444-4444-8444-444444444444";
const SESSION="55555555-5555-4555-8555-555555555555", JWT="l3.dummy.jwt";

for(const scenario of [{language:"en",word:"share",sentence:"share your ideas.",width:1280},
  {language:"zh",word:"分享",sentence:"分享你的主意。",width:390}]){
  test(`L3 ${scenario.language}: Library to saved video word, speech, durable server progress`,async({page},info)=>{
    await page.setViewportSize({width:scenario.width,height:900});
    let saved=false,completed=false,saves=0,sockets=0,microphoneFrames=0,analysisReads=0;
    const unexpected:string[]=[],errors:string[]=[];
    page.on("pageerror",error=>errors.push(error.name));
    await page.addInitScript(token=>localStorage.setItem("sb-ci-dummy-auth-token",JSON.stringify({
      access_token:token,token_type:"bearer",expires_in:3600,expires_at:Math.floor(Date.now()/1000)+3600,
      refresh_token:"dummy-refresh",user:{id:"l3-ci-user",aud:"authenticated",role:"authenticated",email:"l3@ci.invalid",
        app_metadata:{},user_metadata:{},created_at:"2026-01-01T00:00:00Z"},
    })),JWT);
    const video={library_item_id:ITEM,video_id:VIDEO,title:"Video learning journey",thumbnail_url:null,duration_ms:4000,
      source:"youtube",processing_status:"ready",learning_status:"ready",learning_object_count:1,
      learning_prepared_language_code:"vi",language_code:scenario.language,added_at:"2026-01-01T00:00:00Z",
      failure:null,description:null,transcript_available:true};
    const word=()=>({concept_id:CONCEPT,language_code:scenario.language,text:scenario.word,kind:"vocabulary",gloss:"to share",
      list:"saved",saved:true,save_source:"occurrence",status:"backlog",rung:completed?3:0});
    await page.route("**/*",route=>{
      const request=route.request(),url=new URL(request.url()),path=url.pathname;
      if(path.startsWith("/api/v1/v3/")){
        expect(request.headers().authorization).toBe(`Bearer ${JWT}`);
        let body:unknown;
        if(path.endsWith("/learner/me/language-profile"))body={learning_language:scenario.language,support_language:"vi",is_complete:true};
        else if(path.endsWith("/learner/me/library/videos"))body=[video];
        else if(path.endsWith(`/library/videos/${ITEM}`))body=video;
        else if(path.endsWith(`/library/videos/${ITEM}/workspace`))body={library_item_id:ITEM,position_ms:0,region:null};
        else if(path.endsWith(`/library/videos/${ITEM}/transcript`))body={library_item_id:ITEM,language_code:scenario.language,translation_language_code:null,
          segments:[{segment_id:LO,sequence:1,start_ms:0,end_ms:4000,text:scenario.sentence,translation:null,romanizations:[],
            learning_objects:[{learning_object_id:LO,start_codepoint:0,end_codepoint:Array.from(scenario.word).length}]}]};
        else if(path.endsWith(`/learning-objects/${LO}/concept`))body={library_item_id:ITEM,learning_object_id:LO,
          expression:scenario.word,occurrence_text:scenario.word,source_segment_text:scenario.sentence,
          start_codepoint:0,end_codepoint:Array.from(scenario.word).length,learning_language_code:scenario.language,support_language_code:"vi",
          contextual_meaning:"to share",explanation:null,meaning_provenance:"unverified",dictionary_sense:null};
        else if(path.endsWith("/learner/me/words")){
          if(request.method()==="POST"){
            expect(request.postDataJSON()).toEqual({source:"occurrence",library_item_id:ITEM,learning_object_id:LO});
            saved=true;saves++;body=word();
          }else{
            expect(url.searchParams.get("library_item_id")).toBe(ITEM);
            expect(url.searchParams.get("language_code")).toBe(scenario.language);
            body={words:saved?[word()]:[],summary:null};
          }
        }else if(path.endsWith(`/speaking-sessions/${SESSION}`)){
          analysisReads++;
          body={session_id:SESSION,status:completed?"completed":"queued",events:completed?[{concept_id:CONCEPT,text:scenario.word,kind:"framed_use"}]:[]};
        }else if(path.includes("/video-coverage"))return route.fulfill({status:404,contentType:"application/json",body:JSON.stringify({detail:"no profile"})});
        else {unexpected.push(path);return route.abort();}
        return route.fulfill({contentType:"application/json",body:JSON.stringify(body)});
      }
      if(url.origin==="http://localhost:5173"||url.protocol==="blob:")return route.continue();
      unexpected.push(url.origin);return route.abort();
    });
    await page.routeWebSocket("**/learner/me/companion/realtime",socket=>{
      sockets++;expect(socket.url()).not.toContain(JWT);
      socket.onMessage(raw=>{
        if(typeof raw!=="string"){microphoneFrames++;return;}
        const message=JSON.parse(raw);
        if(message.type==="auth")expect(message.token).toBe(JWT);
        else if(message.type==="start"){
          expect(message).toMatchObject({entry:"video",library_item_id:ITEM,target_concept_ids:[CONCEPT],analyze_session:true});
          socket.send(JSON.stringify({type:"ready",max_seconds:60,language_code:scenario.language,topic:"This video"}));
          socket.send(JSON.stringify({type:"audio_format",sample_rate:24000}));socket.send(Buffer.alloc(4800));
          socket.send(JSON.stringify({type:"transcript",role:"companion",text:scenario.sentence}));
          socket.send(JSON.stringify({type:"turn_complete"}));
        }else if(message.type==="end"){
          socket.send(JSON.stringify({type:"ended",reason:"learner_ended",remembered:false,follow_ups:[],
            analysis:{session_id:SESSION,status:"queued"}}));socket.close({code:1000});
        }else unexpected.push("WebSocket:"+message.type);
      });
    });
    await page.goto("/library");
    await page.getByRole("link",{name:"Open",exact:true}).click();
    await page.getByRole("link",{name:/Learn from this video/}).click();
    await expect(page.getByRole("heading",{name:"Learn from this video",exact:true})).toBeVisible();
    await expect(page.getByText("No words saved from this video yet.")).toBeVisible();
    await expect(page.getByRole("link",{name:"Watch or continue this video"})).toHaveAttribute("href",`/library/videos/${ITEM}/watch`);
    await page.getByRole("button",{name:`Explore ${scenario.word}`,exact:true}).click();
    const dialog=page.getByRole("dialog",{name:"Concept",exact:true});
    await dialog.getByRole("button",{name:"Add to my words",exact:true}).click();
    await expect(dialog.getByRole("button",{name:"Saved to my words",exact:true})).toBeDisabled();
    await dialog.getByRole("button",{name:"Close",exact:true}).click();
    await expect(page.getByLabel(`Progress for ${scenario.word}`)).toHaveText("Seen");
    expect(sockets).toBe(0);expect(microphoneFrames).toBe(0);
    await page.getByRole("link",{name:"Choose words and speak",exact:true}).click();
    const proceed=page.getByRole("button",{name:"Continue to speaking",exact:true});
    await expect(proceed).toBeDisabled();
    await page.getByRole("checkbox",{name:new RegExp("^"+scenario.word)}).check();
    await expect(proceed).toBeDisabled();
    await page.getByRole("checkbox",{name:/I agree to stream/}).check();
    expect(sockets).toBe(0);
    await proceed.click();await page.getByRole("button",{name:"Start",exact:true}).click();
    await expect.poll(()=>microphoneFrames).toBeGreaterThan(0);
    await page.getByRole("button",{name:"End",exact:true}).click();
    await expect(page.getByRole("region",{name:"Speaking practice update"})).toContainText("Reviewing");
    await page.getByRole("link",{name:"View progress for this video",exact:true}).click();
    await expect(page.getByLabel(`Progress for ${scenario.word}`)).toHaveText("Seen");
    await page.getByRole("navigation",{name:"Video learning steps"}).getByRole("link",{name:"Word progress",exact:true}).click();
    completed=true;
    await expect(page.getByLabel(`Progress for ${scenario.word}`)).toHaveText("Used with a hint");
    await expect(page.getByRole("region",{name:"Speaking practice update"})).toContainText("Used with support");
    await page.screenshot({path:info.outputPath("l3-video-word-progress.png"),fullPage:true});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
    const framesAfterEnd=microphoneFrames;await page.waitForTimeout(250);expect(microphoneFrames).toBe(framesAfterEnd);
    await page.reload();await expect(page.getByLabel(`Progress for ${scenario.word}`)).toHaveText("Used with a hint");
    expect(saves).toBe(1);expect(sockets).toBe(1);expect(analysisReads).toBeGreaterThan(0);
    expect(unexpected).toEqual([]);expect(errors).toEqual([]);
  });
}

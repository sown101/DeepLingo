import { expect, test, type Page, type Route } from "@playwright/test";

// Real browser/client wiring; all server/Auth responses are synthetic. No live accounts.
const ITEM = "11111111-1111-1111-1111-111111111111";
const VIDEO = "22222222-2222-2222-2222-222222222222";
const SESSION = "33333333-3333-3333-3333-333333333333";
const ACTIVITY = "44444444-4444-4444-4444-444444444444";
const RECEIPT = "55555555-5555-5555-5555-555555555555";
const API = "/api/v1/v3";
type NextMode = "materialization_failed" | "active" | "completed" | "failure";

function json(route: Route, value: unknown, status = 200) {
  return route.fulfill({status,contentType:"application/json",body:JSON.stringify(value)});
}
async function fixture(page: Page, incompleteB = false) {
  const calls: Array<{owner:string;path:string;method:string;body:unknown}> = [];
  let nextMode: NextMode = "active";
  let delay: Promise<void> | null = null;
  let release!: () => void;
  let authOwner = "A";
  let loseReceipt = false;
  const fakeAttempts = new Map<string, string>(); // Synthetic persistence, NOT real DB proof.
  const user = (owner:string) => ({id:owner === "A" ? "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa" : "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",aud:"authenticated",role:"authenticated",email:owner+"@ci.invalid",app_metadata:{},user_metadata:{},created_at:"2026-01-01T00:00:00Z"});
  const activity = (owner:string) => ({status:"ready",reason:null,metadata:{},activity:{session_activity_id:ACTIVITY,activity_type:"cloze",learning_object_id:null,language_code:"en",execution:{cloze_text:owner+" private ______ phrase."}}});
  await page.route("**/*", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin === "https://ci-dummy.supabase.co") {
      if (url.pathname.endsWith("/token")) {
        const body = req.postDataJSON() as {email?:string};
        authOwner = body.email?.startsWith("B") ? "B" : "A";
        return json(route,{access_token:"dummy-"+authOwner+".header.token",token_type:"bearer",expires_in:3600,refresh_token:"dummy-refresh-"+authOwner,user:user(authOwner)});
      }
      if (url.pathname.endsWith("/logout")) return json(route,{});
      if (url.pathname.endsWith("/user")) return json(route,user(authOwner));
      return json(route,{message:"not mocked"},400);
    }
    if (url.pathname.startsWith(API + "/")) {
      const owner = req.headers().authorization?.includes("dummy-B.") ? "B" : "A";
      const path = url.pathname.slice(API.length);
      const body: unknown = req.postData() ? req.postDataJSON() : undefined;
      calls.push({owner,path,method:req.method(),body});
      const item = {library_item_id:ITEM,video_id:VIDEO,title:owner+" private video",thumbnail_url:null,duration_ms:1000,source:"youtube",processing_status:"ready",learning_status:"ready",learning_object_count:2,learning_prepared_language_code:"vi",language_code:"en",added_at:"2026-01-01T00:00:00Z",failure:null,description:null,transcript_available:true};
      if (path === "/learner/me/language-profile") return json(route,{learning_language:owner==="B"&&incompleteB?null:"en",support_language:owner==="B"&&incompleteB?null:"vi",is_complete:!(owner==="B"&&incompleteB)});
      if (path === "/languages") return json(route,[{code:"en",name_en:"English",name_native:"English",script:"Latin",is_active:true,display_order:1},{code:"vi",name_en:"Vietnamese",name_native:"Vietnamese",script:"Latin",is_active:true,display_order:2}]);
      if (path === "/learner/me/library/videos") return json(route,[item]);
      if (path === "/learner/me/library/videos/"+ITEM) return json(route,item);
      if (path === "/learner/me/skills") return json(route,owner==="A"?[{user_id:user(owner).id,language_code:"en",skill:"listening",score:0.8,confidence:0.9,sample_count:2,version:1,updated_at:null}]:[]);
      if (path === "/learner/me/review-queue") return json(route,{available_count:owner==="A"?1:0,due_count:owner==="A"?1:0,overdue_count:0,new_count:0});
      if (path === "/learner/me/review-sessions") return json(route,{status:"active",session:{id:SESSION},progress:{total:1,completed:0,pending:0,ready:1,failed:0,remaining:1,current_position:1},current_activity:activity(owner)});
      if (path.startsWith("/learner/me/review-sessions/")) return json(route,{status:"active",session:{id:SESSION},progress:{total:1,completed:0,pending:0,ready:1,failed:0,remaining:1,current_position:1},current_activity:activity(owner)});
      if (path.endsWith("/learning-sessions")) return json(route,{session_id:SESSION,session_type:"practice",status:"planned",created:false,activity_count:2,next_session_activity_id:ACTIVITY});
      if (path === "/learner/me/video-learning-sessions/"+SESSION+"/next") {
        if (delay) await delay;
        if (nextMode === "failure") return json(route,{detail:{message:"synthetic transient failure"}},503);
        return json(route,{session_id:SESSION,status:nextMode,activity_count:2,completed_count:nextMode==="completed"?2:0,current_activity:nextMode==="active"?activity(owner):null});
      }
      if (path === "/learner/me/session-activities/"+ACTIVITY+"/execute") return json(route,activity(owner));
      if (path === "/learner/me/session-activities/"+ACTIVITY+"/attempts") {
        expect(body).toEqual({raw_response:{text:"learner answer"},submission_id:expect.stringMatching(/^[0-9a-f-]{36}$/)});
        const command = body as {submission_id:string;raw_response:unknown};
        const key = owner+":"+command.submission_id, payload = JSON.stringify(command.raw_response);
        if (fakeAttempts.has(key) && fakeAttempts.get(key)!==payload) return json(route,{detail:"submission_conflict"},409);
        fakeAttempts.set(key,payload);
        if (loseReceipt) { loseReceipt=false; return route.abort("failed"); }
        return json(route,{status:"submitted",attempt:{attempt_id:RECEIPT}});
      }
      if (path === "/learner/me/attempts/"+RECEIPT+"/assess") return json(route,{status:"unassessed",outcome:"uncertain",feedback_text:"Unable to assess confidently — try again."});
      return json(route,{detail:{message:"unmocked route"}},404);
    }
    if (url.origin === "http://localhost:5173") return route.continue();
    return route.abort();
  });
  return {
    loseNextReceipt:() => {loseReceipt=true;}, fakeAttemptCount:()=>fakeAttempts.size,
    calls, setNext:(value: NextMode) => { nextMode=value; },
    holdNext:() => { delay=new Promise<void>((yes) => {release=yes;}); },
    releaseNext:() => { release(); delay=null; },
  };
}
async function login(page: Page, owner: string) {
  await page.getByLabel("Email").fill(owner+"@ci.invalid");
  await page.getByLabel("Password",{exact:true}).fill("synthetic-password");
  await page.getByRole("button",{name:"Sign in",exact:true}).click();
}
const nav = (page:Page, name:string) => page.getByRole("navigation",{name:"Primary"}).getByRole("link",{name,exact:true});
// M1 Q1: web no longer links to video Practice or Progress; in-flight sessions stay reachable by URL.
// Navigate inside the same SPA (no reload), so cache isolation is still what is tested.
const spaGo = (page:Page, path:string) => page.evaluate((p) => {
  window.history.pushState({}, "", p);
  window.dispatchEvent(new PopStateEvent("popstate"));
}, path);

test("W01 same SPA A -> logout -> B isolates dashboard/library/progress/review/practice", async ({page}) => {
  const f = await fixture(page);
  await page.goto("/signin");
  await login(page,"A");
  await expect(page.getByText("Review is available now.")).toBeVisible();
  await expect(page.getByText(/Practice evidence/)).toHaveCount(0);
  await expect(nav(page,"Progress")).toHaveCount(0);
  await nav(page,"Library").click();
  await expect(page.getByText("A private video")).toBeVisible();
  await page.getByRole("link",{name:"Open",exact:true}).click();
  await expect(page.getByRole("link",{name:"Practice",exact:true})).toHaveCount(0); await spaGo(page,"/library/videos/"+ITEM+"/practice");
  await expect(page.getByText("A private",{exact:false}).first()).toBeVisible();
  await page.getByLabel("Your answer for the blank").fill("A private answer");
  await spaGo(page,"/progress");
  await expect(page.getByRole("heading",{name:"Home",exact:true})).toBeVisible();
  await expect(page.getByLabel("80 percent")).toHaveCount(0);
  await page.getByRole("link",{name:"DeepLingo",exact:true}).click();
  await page.getByRole("link",{name:"Open Review",exact:true}).click();
  await page.getByRole("button",{name:"Start review",exact:true}).click();
  await page.getByLabel("Your answer for the blank").fill("A private review input");
  await page.getByRole("button",{name:"Sign out",exact:true}).click();
  await expect(page.getByRole("button",{name:"Sign in",exact:true})).toBeVisible();
  await login(page,"B");
  await expect(page.getByText("No review is available right now.")).toBeVisible();
  await nav(page,"Library").click();
  await expect(page.getByText("B private video")).toBeVisible();
  await expect(page.getByText("A private video")).toHaveCount(0);
  await page.getByRole("link",{name:"DeepLingo",exact:true}).click();
  await page.getByRole("link",{name:"Open Review",exact:true}).click();
  await expect(page.getByRole("heading",{name:"No review is due"})).toBeVisible();
  await expect(page.getByLabel("Your answer for the blank")).toHaveCount(0);
  await nav(page,"Library").click();
  await page.getByRole("link",{name:"Open",exact:true}).click();
  await expect(page.getByRole("link",{name:"Practice",exact:true})).toHaveCount(0); await spaGo(page,"/library/videos/"+ITEM+"/practice");
  await expect(page.getByText("B private",{exact:false}).first()).toBeVisible();
  await expect(page.getByLabel("Your answer for the blank")).toHaveValue("");
  await expect(page.getByText("A private",{exact:false})).toHaveCount(0);
  expect(f.calls.filter((c) => c.owner==="B"&&c.path==="/learner/me/language-profile").length).toBeGreaterThan(0);
});

test("W01 B onboarding is rechecked rather than inheriting A's complete profile", async ({page}) => {
  await fixture(page,true);
  await page.goto("/signin");
  await login(page,"A");
  await expect(page.getByRole("heading",{name:"Home",exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Sign out",exact:true}).click();
  await expect(page.getByRole("button",{name:"Sign in",exact:true})).toBeVisible();
  await login(page,"B");
  await expect(page.getByRole("heading",{name:"Choose your languages"})).toBeVisible();
  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByRole("heading",{name:"Home",exact:true})).toHaveCount(0);
});

test("W02 materialization/error/loading never complete; only explicit /next completes", async ({page}) => {
  const f = await fixture(page);
  f.setNext("materialization_failed");
  await page.goto("/signin");
  await login(page,"A");
  await nav(page,"Library").click();
  await page.getByRole("link",{name:"Open",exact:true}).click();
  await expect(page.getByRole("link",{name:"Practice",exact:true})).toHaveCount(0); await spaGo(page,"/library/videos/"+ITEM+"/practice");
  await expect(page.getByRole("alert")).toContainText("could not be prepared");
  const startCount = f.calls.filter((c) => c.path.endsWith("/learning-sessions")).length;
  await expect(page.getByText("Practice complete")).toHaveCount(0);
  f.setNext("materialization_failed");
  await page.getByRole("button",{name:"Retry",exact:true}).click();
  await expect(page.getByRole("alert")).toContainText("could not be prepared");
  f.setNext("failure");
  await page.getByRole("button",{name:"Retry",exact:true}).click();
  await expect(page.getByRole("alert")).toContainText("failed");
  await expect(page.getByText("Practice complete")).toHaveCount(0);
  f.setNext("active");
  f.holdNext();
  await page.getByRole("button",{name:"Retry",exact:true}).click();
  await expect(page.getByRole("status")).toContainText("Loading");
  await expect(page.getByText("Practice complete")).toHaveCount(0);
  f.releaseNext();
  await page.getByLabel("Your answer for the blank").fill("learner answer");
  await page.getByRole("button",{name:"Check",exact:true}).click();
  await expect(page.getByRole("heading",{name:/Unable to assess confidently/})).toBeVisible();
  await expect(page.getByText("0 of 2")).toBeVisible();
  await expect(page.getByText("Practice complete")).toHaveCount(0);
  f.setNext("completed");
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Practice complete"})).toBeVisible();
  expect(f.calls.filter((c) => c.path.endsWith("/learning-sessions")).length).toBe(startCount);
  expect(f.calls.filter((c) => c.path.endsWith("/attempts")&&c.method==="POST")).toHaveLength(1);
});

for (const flow of ["Practice", "Review"] as const) {
 test("6B-1C "+flow+" browser reload reconciles durable original UUID (synthetic backend)",async({page})=>{
  const f=await fixture(page);
  await page.goto("/signin");await login(page,"A");
  if(flow==="Practice"){
   await nav(page,"Library").click();
   await page.getByRole("link",{name:"Open",exact:true}).click();
   await expect(page.getByRole("link",{name:"Practice",exact:true})).toHaveCount(0); await spaGo(page,"/library/videos/"+ITEM+"/practice");
  }else{
   await page.getByRole("link",{name:"Open Review",exact:true}).click();
   await page.getByRole("button",{name:"Start review",exact:true}).click();
  }
  f.loseNextReceipt();
  await page.getByLabel("Your answer for the blank").fill("learner answer");
  await page.getByRole("button",{name:"Check",exact:true}).click();
  await expect(page.getByRole("button",{name:"Retry submission",exact:true})).toBeVisible();
  const first=f.calls.filter(c=>c.path.endsWith("/attempts")&&c.method==="POST");
  expect(first).toHaveLength(1);
  await page.reload();
  await expect(page.getByRole("heading",{name:/Unable to assess confidently/})).toBeVisible();
  const attempts=f.calls.filter(c=>c.path.endsWith("/attempts")&&c.method==="POST");
  expect(attempts).toHaveLength(2);expect(attempts[1].body).toEqual(attempts[0].body);
  expect(f.fakeAttemptCount()).toBe(1);
  expect(await page.evaluate(()=>localStorage.getItem("deeplingo.pending-submissions.v1"))).toBeNull();
  expect(f.calls.filter(c=>c.path.endsWith("/assess"))).toHaveLength(1);
 });
}

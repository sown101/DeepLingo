import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import type { MyWord } from "../words/wordsModels";
import type { VideoTranscriptView } from "../../lib/api/dto";
import { WordsApi } from "../words/wordsApi";
import { WordActions } from "../words/WordActions";
import { SpeakingPracticeScreen } from "../companion/SpeakingPracticeScreen";
import { VideoLearningScreen } from "./VideoLearningScreen";
import { videoWordCandidates } from "./videoLearningModels";

const ITEM="11111111-1111-4111-8111-111111111111", LO="22222222-2222-4222-8222-222222222222";
const CONCEPT="33333333-3333-4333-8333-333333333333", SESSION="44444444-4444-4444-8444-444444444444";
function word(language="en", rung=0): MyWord {
  return {conceptId:CONCEPT,languageCode:language,text:language==="zh"?"分享":"share",kind:"vocabulary",gloss:"to share",list:"saved",saved:true,
    saveSource:"occurrence",addedAt:null,nextReviewAt:null,status:"backlog",explicit:true,priority:40,levelLabel:null,rung,aboveLevel:false};
}
function transcript(language="en"): VideoTranscriptView {
  const text=language==="zh"?"分享你的主意。":"share your ideas.";
  return {library_item_id:ITEM,language_code:language,translation_language_code:null,segments:[{
    segment_id:LO,sequence:1,start_ms:0,end_ms:4000,text,translation:null,romanizations:[],
    learning_objects:[{learning_object_id:LO,start_codepoint:0,end_codepoint:language==="zh"?2:5}],
  }]};
}
const queries: QueryClient[]=[];
function mount(options: {language?:string;empty?:boolean;failure?:boolean;wrongTranscript?:boolean;profileLanguage?:string;analysis?:boolean;progress?:number}={}) {
  const language=options.language??"en";
  let saved=!options.empty, completed=false;
  const get=vi.fn(async()=>{completed=true;return {session_id:SESSION,status:"completed",events:[{concept_id:CONCEPT,text:word(language).text,kind:"framed_use"}]};});
  const list=vi.fn(async()=>({words:saved?[word(language,completed?3:options.progress??0)]:[],summary:null}));
  const save=vi.fn(async()=>{saved=true;return word(language);});
  const getVideo=vi.fn(async()=>{if(options.failure)throw new Error("not owned");return {library_item_id:ITEM,title:"A real video",language_code:language,processing_status:"ready",learning_status:"ready"};});
  const getTranscript=vi.fn(async()=>({...transcript(language),library_item_id:options.wrongTranscript?CONCEPT:ITEM}));
  const container={library:{getVideo},playback:{getTranscript,getConcept:vi.fn(async()=>({
      expression:word(language).text,contextual_meaning:"to share",meaning_provenance:"dictionary",dictionary_sense:null,source_segment_text:transcript(language).segments[0].text,
    }))},words:{list,save},onboarding:{loadProfile:vi.fn(async()=>({learning_language:options.profileLanguage??language,support_language:"vi"}))},client:{get},
  } as unknown as AppContainer;
  const query=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});queries.push(query);
  render(<MemoryRouter initialEntries={[{pathname:`/library/videos/${ITEM}/learn`,state:options.analysis?{videoId:ITEM,speakingAnalysis:{session_id:SESSION,status:"queued"}}:null}]}>
    <QueryClientProvider client={query}><ContainerProvider container={container}><Routes>
      <Route path="/library/videos/:libraryItemId/learn" element={<VideoLearningScreen/>}/>
      <Route path="/companion/speak" element={<SpeakingPracticeScreen/>}/>
    </Routes></ContainerProvider></QueryClientProvider></MemoryRouter>);
  return {list,save,getVideo,getTranscript,get,query};
}
afterEach(()=>{queries.splice(0).forEach(q=>q.clear());});

describe("L3 video learning loop",()=>{
  it("keeps the shared save action usable without a router",async()=>{
    const query=new QueryClient({defaultOptions:{queries:{retry:false}}});queries.push(query);
    const container={words:{save:vi.fn(async()=>word())}} as unknown as AppContainer;
    render(<QueryClientProvider client={query}><ContainerProvider container={container}>
      <WordActions save={{source:"occurrence",library_item_id:ITEM,learning_object_id:LO}}/>
    </ContainerProvider></QueryClientProvider>);
    await userEvent.click(screen.getByRole("button",{name:"Add to my words"}));
    expect(await screen.findByRole("button",{name:"Saved to my words"})).toBeDisabled();
  });

  it.each(["en","zh"])("scopes %s words and links the owned video to speaking",async(language)=>{
    const api=mount({language});
    expect(await screen.findByRole("heading",{name:"Learn from this video"})).toBeVisible();
    expect(await screen.findByRole("button",{name:`Explore ${word(language).text}`})).toBeVisible();
    expect(api.list).toHaveBeenCalledWith(language,ITEM);
    const speak=await screen.findByRole("link",{name:"Choose words and speak"});
    expect(speak).toHaveAttribute("href",`/companion/speak?entry=video&item=${ITEM}&scope=video`);
    await userEvent.click(speak);
    expect(await screen.findByRole("checkbox",{name:new RegExp(`^${word(language).text}`)})).not.toBeChecked();
    expect(screen.getByRole("button",{name:"Continue to speaking"})).toBeDisabled();
    expect(screen.getByRole("checkbox",{name:/I agree to stream/})).not.toBeChecked();
    expect(api.save).not.toHaveBeenCalled();
  });
  it("saves a prepared word through the existing selector-only contract then enables speaking",async()=>{
    const api=mount({empty:true});
    expect(await screen.findByText("No words saved from this video yet.")).toBeVisible();
    expect(screen.queryByRole("link",{name:"Choose words and speak"})).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button",{name:"Explore share"}));
    const dialog=await screen.findByRole("dialog",{name:"Concept"});
    await userEvent.click(within(dialog).getByRole("button",{name:"Add to my words"}));
    await waitFor(()=>expect(api.save).toHaveBeenCalledWith({source:"occurrence",library_item_id:ITEM,learning_object_id:LO}));
    await userEvent.click(within(dialog).getByRole("button",{name:"Close"}));
    expect(await screen.findByRole("link",{name:"Choose words and speak"})).toBeVisible();
    expect(screen.getByLabelText("Progress for share")).toHaveTextContent("Seen");
  });
  it("does not query words or transcripts for an unavailable Library item",async()=>{
    const api=mount({failure:true});
    await screen.findByRole("heading",{name:"Video unavailable"});
    expect(api.list).not.toHaveBeenCalled();expect(api.getTranscript).not.toHaveBeenCalled();
  });
  it("rejects a transcript returned for a different Library item",async()=>{
    mount({wrongTranscript:true});
    await screen.findByText("Words in context could not be loaded.");
    expect(screen.queryByRole("button",{name:"Explore share"})).not.toBeInTheDocument();
  });
  it("requires an explicit language change before speaking about a different-language video",async()=>{
    mount({language:"zh",profileLanguage:"en"});
    expect(await screen.findByRole("link",{name:"Choose the video's language"})).toHaveAttribute("href","/onboarding");
    expect(screen.queryByRole("link",{name:"Choose words and speak"})).not.toBeInTheDocument();
  });
  it("shows server word-use stages without upgrading words from watching or saving",async()=>{
    const api=mount({progress:4});
    expect(await screen.findByLabelText("Progress for share")).toHaveTextContent("Used on your own");
    expect(screen.queryByText(/mastered|official score/i)).not.toBeInTheDocument();
    expect(api.save).not.toHaveBeenCalled();
  });
  it("continues owned analysis after returning from speaking and refetches the server rung",async()=>{
    const api=mount({analysis:true});
    await screen.findByText(/Used with support/);
    await waitFor(()=>expect(screen.getByLabelText("Progress for share")).toHaveTextContent("Used with a hint"));
    expect(api.get).toHaveBeenCalledWith(`/learner/me/speaking-sessions/${SESSION}`);
    expect(api.save).not.toHaveBeenCalled();
  });
  it("serializes only an optional owned-video selector in the existing word-list request",async()=>{
    const get=vi.fn(async(_path: string)=>({words:[],summary:null}));
    const api=new WordsApi({get} as never);
    await api.list("zh",ITEM);await api.list("en");await api.list();
    expect(get.mock.calls.map(x=>x[0])).toEqual([
      `/learner/me/words?language_code=zh&library_item_id=${ITEM}`,"/learner/me/words?language_code=en","/learner/me/words",
    ]);
  });
});

describe("video word candidates",()=>{
  it("uses Unicode codepoints, deduplicates occurrences and refuses invalid spans",()=>{
    const value=transcript("zh");value.segments[0].text="😀分享主意";
    value.segments[0].learning_objects=[{learning_object_id:LO,start_codepoint:1,end_codepoint:3},
      {learning_object_id:LO,start_codepoint:1,end_codepoint:3},{learning_object_id:CONCEPT,start_codepoint:0,end_codepoint:99}];
    expect(videoWordCandidates(value)).toEqual([{learningObjectId:LO,expression:"分享",sentence:"😀分享主意",startMs:0}]);
    expect(videoWordCandidates(undefined)).toEqual([]);
  });
});

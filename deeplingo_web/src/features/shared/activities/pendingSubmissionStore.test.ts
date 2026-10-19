import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ActivityAttemptApi } from "./activityAttemptApi";
import { PendingSubmissionStore, PENDING_SUBMISSIONS_KEY, type PendingEnvelope, type PendingStorage } from "./pendingSubmissionStore";
import { ApiClient } from "../../../lib/api/apiClient";
import type { AuthGateway } from "../../../lib/auth/authGateway";
import { activityExecutions, attemptReceipts, ids } from "../../../contracts/backendV1Fixtures";

const execution = activityExecutions.cloze;
const receipt = attemptReceipts.created;
const attemptId = ids.attempt;
const feedback = {status:"assessed",outcome:"correct",correct:true,score:1,feedback_text:"Correct."};
let principal: string | null = "A";
class MemoryPendingStorage implements PendingStorage {
 value: PendingEnvelope | null = null;
 async get() { return this.value ? structuredClone(this.value) : null; }
 async put(value: PendingEnvelope) { this.value = structuredClone(value); }
 async deleteIfPrincipal(principalId?: string) {
  if (!principalId || this.value?.principalId === principalId) this.value = null;
 }
}
let persistence: MemoryPendingStorage;
const gateway: AuthGateway = {
 getClient:()=>{throw new Error("unused");}, currentSession:async()=>principal?{userId:principal,accessToken:"synthetic.jwt"}:null,
 onAuthStateChange:()=>()=>{}, signIn:async()=>{},signOut:async()=>{},signUp:async()=>({needsConfirmation:false}),
 resetPassword:async()=>{},updatePassword:async()=>{},
};
const client = () => new ApiClient({baseUrl:"/api/v1/v3",authGateway:gateway});
 const api = () => {const a=new ActivityAttemptApi(client(),new PendingSubmissionStore(persistence));a.setContext("practice:item",ids.session);return a;};
const json = (body:unknown,status=200) => new Response(JSON.stringify(body),{status,headers:{"Content-Type":"application/json"}});
describe("6B-1C durable submission transport",()=>{
 beforeEach(()=>{localStorage.clear();persistence=new MemoryPendingStorage();principal="A";});
 afterEach(()=>vi.unstubAllGlobals());
 it("persists UUID and exact raw response before POST; reconstructed client reconciles lost receipt",async()=>{
  const bodies:Record<string,unknown>[]=[];
  vi.stubGlobal("fetch",vi.fn(async(url:string,init:RequestInit)=>{
   if(url.endsWith("/execute"))return json(execution);
   if(url.endsWith("/assess"))return json(feedback);
   const body=JSON.parse(init.body as string);bodies.push(body);
   const saved=persistence.value!;
   expect(saved.records["practice:item"].submissionId).toBe(body.submission_id);
   expect(Object.keys(body).sort()).toEqual(["raw_response","submission_id"]);
   if(bodies.length===1)throw new TypeError("simulated receipt loss; fake commit only");
   return json(receipt);
  }));
   await expect(api().submitAttempt(ids.sessionActivity,{text:"  Exact Á!  "})).rejects.toMatchObject({kind:"network"});
  const restarted=api();
  const restored=await restarted.recoverPending();
   expect(restored?.receipt.attemptId).toBe(attemptId);
   expect(restored?.sessionId).toBe(ids.session);
  expect(bodies[1]).toEqual(bodies[0]);
   await restarted.assessAttempt(attemptId);
  expect(persistence.value).toBeNull();
 });
 it("known receipt survives client recreation and retries assessment without another Attempt POST",async()=>{
  let posts=0,assessments=0;
  vi.stubGlobal("fetch",vi.fn(async(url:string)=>{
   if(url.endsWith("/execute"))return json(execution);
   if(url.endsWith("/assess")){if(++assessments===1)throw new TypeError("receipt loss");return json(feedback);}
   posts++;return json(receipt);
  }));
   const first=api();await first.submitAttempt(ids.sessionActivity,{text:"answer"});
   await expect(first.assessAttempt(attemptId)).rejects.toMatchObject({kind:"network"});
   const restarted=api();expect((await restarted.recoverPending())?.receipt.attemptId).toBe(attemptId);
   await restarted.assessAttempt(attemptId);expect(posts).toBe(1);expect(assessments).toBe(2);
 });
 it("a changed answer cannot replace pending response or issue a POST",async()=>{
  const fetch=vi.fn(async()=>{throw new TypeError("offline");});vi.stubGlobal("fetch",fetch);
   const first=api();await expect(first.submitAttempt(ids.sessionActivity,{text:"first"})).rejects.toThrow();
   await expect(first.submitAttempt(ids.sessionActivity,{text:"changed"})).rejects.toMatchObject({kind:"conflict",status:409});
  expect(fetch).toHaveBeenCalledTimes(1);
 });
 it("409 retains original key and is never success",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>json({detail:"submission_conflict"},409)));
   await expect(api().submitAttempt(ids.sessionActivity,{text:"answer"})).rejects.toMatchObject({kind:"conflict"});
  expect((await new PendingSubmissionStore(persistence).read("A","practice:item"))?.rawResponse).toEqual({text:"answer"});
 });
 it("A25: 409 activity_closed drops the never-stored answer so the next question can be answered",async()=>{
  const bodies:Record<string,unknown>[]=[];
  vi.stubGlobal("fetch",vi.fn(async(_url:string,init:RequestInit)=>{
   bodies.push(JSON.parse(init.body as string));
   return bodies.length===1?json({detail:"activity_closed"},409):json(receipt);
  }));
  const a=api();
  await expect(a.submitAttempt(ids.sessionActivity,{text:"answer"})).rejects.toMatchObject({kind:"conflict",detail:{message:"activity_closed"}});
  expect(persistence.value).toBeNull();
  expect((await a.submitAttempt("other-activity",{text:"next"})).attemptId).toBe(attemptId);
  expect(bodies[1].submission_id).not.toBe(bodies[0].submission_id);
 });
 it("A25: recovery on a closed question resends first; a refused resend (nothing stored) drops the answer",async()=>{
  const bodies:unknown[]=[];
  vi.stubGlobal("fetch",vi.fn(async(url:string,init:RequestInit)=>{
   if(url.endsWith("/execute"))return json({detail:"activity_closed"},409);
   bodies.push(JSON.parse(init.body as string));
   if(bodies.length===1)throw new TypeError("receipt loss");
   return json({detail:"activity_closed"},409);
  }));
  await expect(api().submitAttempt(ids.sessionActivity,{text:"answer"})).rejects.toMatchObject({kind:"network"});
  await expect(api().recoverPending()).rejects.toMatchObject({kind:"conflict",detail:{message:"activity_closed"}});
  expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);
  expect(persistence.value).toBeNull();
 });
 it("A25: recovery on a closed question whose answer was stored gets the same Attempt back and finishes it",async()=>{
  const bodies:unknown[]=[];
  vi.stubGlobal("fetch",vi.fn(async(url:string,init:RequestInit)=>{
   if(url.endsWith("/execute"))return json({detail:"activity_closed"},409);
   if(url.endsWith("/assess"))throw new Error("a closed question is never assessed");
   bodies.push(JSON.parse(init.body as string));
   if(bodies.length===1)throw new TypeError("receipt loss");
   return json(receipt);
  }));
  await expect(api().submitAttempt(ids.sessionActivity,{text:"answer"})).rejects.toMatchObject({kind:"network"});
  await expect(api().recoverPending()).rejects.toMatchObject({kind:"conflict",detail:{message:"activity_closed"}});
  expect(bodies).toHaveLength(2);expect(bodies[1]).toEqual(bodies[0]);
  expect(persistence.value).toBeNull();
 });
 it("A25: 409 activity_closed on assess finishes the pending answer; other assess failures keep it",async()=>{
  let assessments=0;
  vi.stubGlobal("fetch",vi.fn(async(url:string)=>{
   if(url.endsWith("/assess"))return ++assessments===1?json({detail:"Activity is not materialized"},422):json({detail:"activity_closed"},409);
   return json(receipt);
  }));
  const a=api();await a.submitAttempt(ids.sessionActivity,{text:"answer"});
  await expect(a.assessAttempt(attemptId)).rejects.toMatchObject({kind:"validation"});
  expect(persistence.value?.records["practice:item"].attemptId).toBe(attemptId);
  await expect(a.assessAttempt(attemptId)).rejects.toMatchObject({kind:"conflict",detail:{message:"activity_closed"}});
  expect(persistence.value).toBeNull();
 });
 it("storage denial prevents the first POST",async()=>{
  const blocked: PendingStorage={get:async()=>null,put:async()=>{throw new Error("storage denied");},deleteIfPrincipal:async()=>{}};
  const fetch=vi.fn();vi.stubGlobal("fetch",fetch);
  const a=new ActivityAttemptApi(client(),new PendingSubmissionStore(blocked));
  await expect(a.submitAttempt("activity",{text:"answer"})).rejects.toThrow("storage denied");
  expect(fetch).not.toHaveBeenCalled();
 });
 it("A -> logout -> B cannot resume A; same principal restart preserves state",async()=>{
  const store=new PendingSubmissionStore(persistence),first=await store.prepare("A","review","activity","session",{selected_option:2});
  expect((await new PendingSubmissionStore(persistence).read("A","review"))?.submissionId).toBe(first.submissionId);
  await persistence.deleteIfPrincipal("A");expect(await store.read("B","review")).toBeNull();
  await store.prepare("A","review","activity","session",{text:"A private"});expect(await store.read("B","review")).toBeNull();
 });
 it("a late A receipt cannot populate B pending state",async()=>{
  let release!:(response:Response)=>void;
  vi.stubGlobal("fetch",vi.fn(()=>new Promise<Response>(yes=>{release=yes;})));
   const pending=api().submitAttempt(ids.sessionActivity,{text:"A private"});
  await vi.waitFor(()=>expect(release).toBeDefined());
  principal="B";await persistence.deleteIfPrincipal("A");release(json(receipt));
  await expect(pending).rejects.toMatchObject({kind:"unauthorized"});
  expect(await new PendingSubmissionStore(persistence).read("B","practice:item")).toBeNull();
 });
 it("authority fields never enter transport storage; malformed persisted state fails closed",async()=>{
  const store=new PendingSubmissionStore(persistence);
  await expect(store.prepare("A","review","a","s",{text:"x",score:1} as never)).rejects.toThrow();
  localStorage.setItem(PENDING_SUBMISSIONS_KEY,JSON.stringify({principalId:"A",records:{review:{activityId:"a",sessionId:"s",submissionId:crypto.randomUUID(),rawResponse:{text:"x"},mastery:1}}}));
  await expect(store.read("A","review")).rejects.toThrow();
 });
 it("practice/review contexts share protocol but retain independent pending keys",async()=>{
  const store=new PendingSubmissionStore(persistence);
  const p=await store.prepare("A","practice:item","p","s",{text:"practice"});
  const r=await store.prepare("A","review","r","s2",{selected_option:0});
  expect(p.submissionId).not.toBe(r.submissionId);
  await store.receipt("A","review",r.submissionId,"receipt");await store.complete("A","receipt");
  expect(await store.read("A","review")).toBeNull();expect((await store.read("A","practice:item"))?.submissionId).toBe(p.submissionId);
 });
 it("waits for strict storage acknowledgement before any network POST",async()=>{
  let release!:()=>void;
  const pendingWrite=new Promise<void>(resolve=>{release=resolve;});
  persistence.put=async value=>{await pendingWrite;persistence.value=structuredClone(value);};
  const fetch=vi.fn(async()=>json(receipt));vi.stubGlobal("fetch",fetch);
   const submission=api().submitAttempt(ids.sessionActivity,{text:"answer"});
  await vi.waitFor(()=>expect(release).toBeDefined());
  expect(fetch).not.toHaveBeenCalled();
  release();await submission;
  expect(fetch).toHaveBeenCalledTimes(1);
 });
 it("auth switch during the durability wait prevents A's POST under B",async()=>{
  let release!:()=>void;
  const pendingWrite=new Promise<void>(resolve=>{release=resolve;});
  persistence.put=async value=>{await pendingWrite;persistence.value=structuredClone(value);};
  const fetch=vi.fn();vi.stubGlobal("fetch",fetch);
   const submission=api().submitAttempt(ids.sessionActivity,{text:"A private"});
  await vi.waitFor(()=>expect(release).toBeDefined());
  principal="B";
  release();
  await expect(submission).rejects.toMatchObject({kind:"unauthorized"});
  expect(fetch).not.toHaveBeenCalled();
  expect(await new PendingSubmissionStore(persistence).read("B","practice:item")).toBeNull();
 });
 it("transient recovery failure retains the original Review command",async()=>{
  const review=new ActivityAttemptApi(client(),new PendingSubmissionStore(persistence));
   review.setContext("review",ids.session);
  let online=false;
  vi.stubGlobal("fetch",vi.fn(async(url:string)=>{
   if(!online)throw new TypeError("offline");
   if(url.endsWith("/execute"))return json(execution);
   return json(receipt);
  }));
   await expect(review.submitAttempt(ids.sessionActivity,{text:"review answer"})).rejects.toMatchObject({kind:"network"});
  const original=(await new PendingSubmissionStore(persistence).read("A","review"))!;
  await expect(review.recoverPending()).rejects.toMatchObject({kind:"network"});
  expect((await new PendingSubmissionStore(persistence).read("A","review"))?.submissionId).toBe(original.submissionId);
  online=true;
   expect((await review.recoverPending())?.receipt.attemptId).toBe(attemptId);
  expect((await new PendingSubmissionStore(persistence).read("A","review"))?.submissionId).toBe(original.submissionId);
 });
 it("migrates same-principal legacy pending only after durable write",async()=>{
  const old={principalId:"A",records:{review:{activityId:"a",sessionId:"s",submissionId:crypto.randomUUID(),rawResponse:{text:"old"}}}};
  localStorage.setItem(PENDING_SUBMISSIONS_KEY,JSON.stringify(old));
  expect((await new PendingSubmissionStore(persistence).read("A","review"))?.submissionId).toBe(old.records.review.submissionId);
  expect(persistence.value).toEqual(old);
  expect(localStorage.getItem(PENDING_SUBMISSIONS_KEY)).toBeNull();
 });
 it("quarantines stale A IndexedDB before migrating B's legacy record",async()=>{
  const store=new PendingSubmissionStore(persistence);
  await store.prepare("A","review","a","s",{text:"A private"});
  const old={principalId:"B",records:{review:{activityId:"b",sessionId:"s2",submissionId:crypto.randomUUID(),rawResponse:{text:"B answer"}}}};
  localStorage.setItem(PENDING_SUBMISSIONS_KEY,JSON.stringify(old));
  expect((await new PendingSubmissionStore(persistence).read("B","review"))?.submissionId).toBe(old.records.review.submissionId);
  expect(persistence.value).toEqual(old);
  expect(localStorage.getItem(PENDING_SUBMISSIONS_KEY)).toBeNull();
 });
});

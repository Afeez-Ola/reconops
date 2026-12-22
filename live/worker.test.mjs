import test from "node:test";
import assert from "node:assert/strict";
import {handle,validateModel,independentValidation,projectPaper} from "./worker.mjs";
const token="a".repeat(40);
const env={RECONOPS_OPERATOR_TOKEN:token,ALPACA_PAPER_KEY_ID:"example-paper-key",ALPACA_PAPER_SECRET_KEY:"example-paper-secret"};
const advice={hypotheses:[{hypothesis:"Delayed extract",evidence_ids:["FUND-001","CUST-001"],counter_evidence:"No timing facts",next_check:"Read source logs"}]};
const req=(path,opts={})=>new Request("https://lab.invalid"+path,{method:path==="/api/v2/paper"?"GET":"POST",headers:{Authorization:"Bearer "+token},...opts});
test("private API rejects unauthorized and unconfigured token",async()=>{
 assert.equal((await handle(req("/api/v2/paper",{headers:{}}),env)).status,401);
 assert.equal((await handle(req("/api/v2/investigate"),{})).status,401);
});
test("no write endpoints, no arbitrary prompts",async()=>{
 assert.equal((await handle(req("/v2/orders"),env)).status,404);
 assert.equal((await handle(req("/api/v2/paper",{method:"POST"}),env)).status,405);
 assert.equal((await handle(req("/api/v2/investigate",{body:"arbitrary prompt"}),env)).status,400);
});
test("model output must cite known evidence",()=>{
 assert.ok(validateModel(JSON.stringify(advice)));
 assert.equal(validateModel({hypotheses:[{...advice.hypotheses[0],evidence_ids:["FAKE"]}]}),null);
 assert.equal(validateModel("not JSON"),null);
 assert.equal(independentValidation().status,"BLOCKED");
});
test("live binding invoked with fixed evidence and independent veto",async()=>{
 let called=0;
 const r=await handle(req("/api/v2/investigate"),{...env,AI:{run:async(model,options)=>{
 ++called;assert.match(model,/llama/);assert.equal(options.max_tokens,600);assert.match(options.messages[1].content,/BROKER-001/);
 return {response:JSON.stringify(advice),model:"actual-model"};}}});
 assert.equal(r.status,200);const d=await r.json();assert.equal(d.mode,"LIVE_MODEL");assert.equal(d.model,"actual-model");assert.equal(d.validation.status,"BLOCKED");assert.equal(called,1);
});
test("invalid AI response fails closed",async()=>{
 const r=await handle(req("/api/v2/investigate"),{...env,AI:{run:async()=>({response:"fake"})}});
 assert.equal(r.status,422);
});
test("paper API refuses missing keys and exclusively GETs paper hostname",async()=>{
 assert.equal((await handle(req("/api/v2/paper"),{RECONOPS_OPERATOR_TOKEN:token})).status,503);
 let paths=[];
 const r=await handle(req("/api/v2/paper"),env,async(url,o)=>{
 assert.equal(new URL(url).hostname,"paper-api.alpaca.markets");assert.equal(o.method,"GET");assert.equal(o.redirect,"error");
 paths.push(new URL(url).pathname);assert.equal(o.headers["APCA-API-KEY-ID"],env.ALPACA_PAPER_KEY_ID);
 return new Response(JSON.stringify([{symbol:"DEMO",qty:"3",account_id:"not-to-be-returned",secret:"not-to-be-returned"}]));
 });
 assert.equal(r.status,200);const d=await r.json();
 assert.deepEqual(paths.sort(),["/v2/account/activities/FILL","/v2/orders","/v2/positions"]);
 assert.equal(d.mode,"LIVE_PAPER_API");assert.equal(d.records.orders[0].symbol,"DEMO");assert.ok(!JSON.stringify(d).includes("not-to-be-returned"));
});
test("paper transport error does not expose keys",async()=>{
 const r=await handle(req("/api/v2/paper"),env,async()=>new Response("",{status:401}));
 assert.equal(r.status,502);assert.ok(!(await r.text()).includes(env.ALPACA_PAPER_SECRET_KEY));
});
test("paper projection caps rows",()=>assert.equal(projectPaper("orders",Array.from({length:64},()=>({id:"a"}))).length,50));

test("empty POST stream is accepted",async()=>{const r=await handle(req("/api/v2/investigate",{body:"{}"}),{RECONOPS_OPERATOR_TOKEN:token});assert.equal(r.status,503)});

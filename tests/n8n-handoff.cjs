// Manual fixture for a disposable n8n container with no external network.
const fs=require('node:fs'), http=require('node:http'), assert=require('node:assert/strict');
const flows=['04-runner-dispatch','05-collect-runner-results'].map(file=>require('/workflows/basic-b/'+file+'.json'));
for(const flow of flows){
  assert.equal(flow.active,false);
  for(const node of flow.nodes){
    if(node.type.endsWith('scheduleTrigger'))Object.assign(node,{type:'n8n-nodes-base.manualTrigger',typeVersion:1,parameters:{}});
    const p=node.parameters;
    if(!p.url)continue;
    p.url=p.url.replace(/https:\/\/api\.github\.com|http:\/\/host\.docker\.internal:8787/g,'http://127.0.0.1:9911');
    assert.ok(p.url.includes('127.0.0.1:9911'));
    p.authentication='none';
  }
}
fs.writeFileSync('/tmp/fixture.json',JSON.stringify(flows));
const issue={number:1,title:'Example',state:'open',labels:[{name:'Approved'},{name:'Keep'}],user:{login:'human'}};
let submitted,pr,comments=0,summaries=0;
const sha='a'.repeat(40);
const revision=process.env.TEST_FIX_PASS==='1';
const repo={full_name:'owner/repo'};
const base=process.env.FACTORY_BASE_BRANCH||'main';
function factoryPR(ref){
  return {number:2,state:'open',user:{login:'app[bot]'},body:'<!-- factory-runner-pr -->',
    base:{ref:base,repo},head:{ref,sha,repo},html_url:'https://example.invalid/pr/2'};
}
if(revision) pr=factoryPR('issue-1');
function reply(method,path,body){
  if(path==='/v1/active')return {active:null,build_enabled:true,issue:1};
  if(path==='/issues')return [issue];
  if(path==='/issues/1/events')return [{event:'labeled',label:{name:'Approved'},id:123,actor:{login:'human'},created_at:'2026-12-14T21:15:00Z'}];
  if(path==='/issues/1/comments'){
    if(method==='GET')return [{user:{login:'app[bot]'},body:'Specification\n<!-- factory-refined -->',created_at:'2026-12-14T21:10:00Z'}];
    comments++;return {id:123};
  }
  if(path==='/v1/tasks'){
    assert.equal(body.issue_number,1);
    assert.equal(body.approval_event_id,'123');
    assert.equal(body.issue_author,'human');
    assert.ok(!submitted);
    submitted=body;
    return {run_id:body.run_id,task_id:body.task_id,status:'queued'};
  }
  if(path==='/issues/1/labels'){
    assert.equal(method,'PUT');
    assert.deepEqual(body,['Keep',issue.labels.some(l=>l.name==='Building')?'Your QA':'Building']);
    issue.labels=body.map(name=>({name}));
    return issue.labels;
  }
  if(path==='/v1/results')return [{run_id:submitted.run_id,task_id:submitted.task_id,status:'done',updated_at:'2026-12-14T21:30:00Z',
    result:{base_branch:process.env.TEST_RUNNER_BASE||base,revision_pr:revision?2:undefined,status:'done',summary:'Fixture',test_output:'1 passed',test_exit_code:0,test_timed_out:false,test_output_truncated:false,test_command:['test'],branch:'issue-1',flagged_files:[],commit:sha}}];
  if(path==='/issues/1')return issue;
  if(path==='/pulls'){
    if(method==='GET')return pr?[pr]:[];
    assert.ok(!pr && !revision);
    assert.equal(body.head,'issue-1');
    assert.equal(body.base,base);
    assert.ok(body.body.includes('1 passed'));
    return pr=factoryPR(body.head);
  }
  if(path==='/issues/2/comments'){if(method==='GET')return [];summaries++;return {id:345};}
  if(path==='/v1/results/ack'){
    assert.equal(body.run_id,submitted.run_id);
    assert.equal(issue.labels[1].name,'Your QA');
    assert.equal(comments,1);
    assert.equal(summaries,1);
    fs.writeFileSync('/tmp/passed',revision?'Same branch and existing PR, QA, one summary and acknowledgement.':'One submission, one PR, QA, one summary and acknowledgement.\n');
    return {ok:true};
  }
  throw Error('Unexpected request');
}
http.createServer(async(req,res)=>{
  let text='';
  for await(const chunk of req)text+=chunk;
  const path=new URL(req.url,'http://localhost').pathname.replace('/repos/owner/repo/','/');
  console.log(req.method,path);
  const data=reply(req.method,path,text?JSON.parse(text):null);
  res.setHeader('content-type','application/json');
  res.end(JSON.stringify(data));
}).listen(9911,'127.0.0.1');

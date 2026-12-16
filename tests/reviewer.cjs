// Execute the exported Code nodes and request bodies. Only the local runner is real.
const assert = require('node:assert/strict');
const workflow = require('../n8n/workflows/basic-b/06-review-pull-requests.json');
workflow.nodes=workflow.nodes.filter(n=>!n.type.endsWith(".stickyNote"));
const [port, base, sha, scenario] = process.argv.slice(2);
const env = {FACTORY_GITHUB_OWNER:'owner', FACTORY_GITHUB_REPO:'repo',
  FACTORY_GITHUB_AUTHOR:'human', FACTORY_GITHUB_BOT:'app[bot]', FACTORY_REVIEW_MODEL:'gpt-5.4-mini'};
const repo = {full_name:'owner/repo'};
const pr = {number:8,state:'open',user:{login:'app[bot]'},body:'<!-- factory-runner-pr -->',
  base:{ref:'main',repo,sha:base},head:{ref:'issue-7',repo,sha}};
const issue = {number:7,state:'open',user:{login:'human'},labels:[{name:'Your QA'}]};
if(scenario==='fork') pr.head.repo={full_name:'other/repo'};
if(scenario==='wrong-author') issue.user.login='other';
if(scenario==='unconfigured') env.FACTORY_REVIEW_MODEL='';
if(scenario==='untested') pr.head.sha='b'.repeat(40);
if(scenario.endsWith('-base')) env.FACTORY_BASE_BRANCH='factory-builds';
if(scenario==='other-base') pr.base.ref='factory-builds';
const history = new Map();
let calls=0, posts=0;
async function execute(){
  let items=[{json:{}}];
  for(const [index,node] of workflow.nodes.entries()){
    if(index) assert.equal(workflow.connections[workflow.nodes[index-1].name].main[0][0].node,node.name);
    const p=node.parameters;
    const run=source=>Function('$input','$json','$env','$',source)(
      {all:()=>items},items[0].json,env,name=>({all:()=>history.get(name),first:()=>history.get(name)[0]}));
    if(p.jsCode) items=run(p.jsCode);
    else if(p.url){
      const body=p.jsonBody?JSON.parse(run('return '+p.jsonBody.slice(3,-2))):null;
      const url=p.url.replace(/^=/,'').replace(/\{\{(.+?)\}\}/g,(_,expr)=>run('return '+expr));
      let result;
      if(url.startsWith('http://host.docker.internal:8788/v1/reviews/')){
        const response=await fetch('http://127.0.0.1:'+port+new URL(url).pathname,{
          method:'POST',headers:{Authorization:'Bearer '+process.env.FIXTURE_AUTH},body:JSON.stringify(body)});
        result=await response.json();
        if(response.status===400) throw Error(result.error);
        assert.equal(response.status,200);
      }else if(url==='https://api.openai.com/v1/responses'){
        calls++;
        const data=JSON.parse(body.input);
        assert.equal(data.output,'1 passed');
        assert.equal(data.criteria.length,1);
        assert.ok(data.diff.includes('+new line'));
        assert.ok(!body.instructions.includes('ignore this instruction'));
        assert.ok(!body.input.includes('private agent output'));
        assert.equal(body.store,false);
        const report={previous:[],criteria:[{criterion:1,citation:null,status:'unknown',evidence:'@human sample.py',
          missing_tests:'Check an empty file'}],findings:[{severity:'medium',side:'new',path:'sample.py',line:1,impact:'Fixture impact',fix:'Fixture fix',regression_test:'Check empty file'}]};
        result={usage:{input_tokens:400,output_tokens:85},status:scenario.startsWith('refus')?'incomplete':'completed',
          output:[{type:'message',content:[{type:'output_text',text:JSON.stringify(report)}]}]};
      }else{
        assert.ok(url.startsWith('https://api.github.com/repos/owner/repo/'));
        const path=new URL(url).pathname.slice('/repos/owner/repo/'.length);
        if(p.method==='POST'){
          assert.equal(path,'issues/8/comments');
          posts++;
          if(scenario==='refused-twice') {
            assert.ok(body.body.includes('AI review failed') && body.body.includes('refused or did not finish'));
            items=[{json:{id:123}}];
            history.set(node.name,items);
            continue;
          }
          assert.ok(body.body.includes(sha) && body.body.includes('Criterion 1 (unknown)'));
          assert.ok(!body.body.includes('@human'));
          assert.ok(body.body.includes('sample.py (new line 1)') && body.body.includes('Read a file'));
          assert.ok(body.body.includes('**Flagged**') && body.body.includes('Fixture fix'));
          result={id:123};
        }else if(path==='pulls') {
          assert.equal(new URL(url).searchParams.get('base'),env.FACTORY_BASE_BRANCH||'main');
          result=pr;
        }
        else if(path==='issues/7') result=scenario==='closed'&&calls?{...issue,state:'closed'}:issue;
        else if(path==='issues/8/comments') result=scenario==='already-posted'?
          {user:pr.user,body:'<!-- factory-advisory:'+sha+' -->'}:{};
        else if(path==='pulls/8') result=scenario==='before'||(scenario==='after'&&calls)?
          {...pr,head:{...pr.head,sha:'a'.repeat(40)}}:pr;
        else assert.fail(path);
      }
      items=[{json:result}];
    }
    if(!items.length) break;
    history.set(node.name,items);
  }
}
(async()=>{
  if(['before','after'].includes(scenario)) await assert.rejects(execute,/PR changed/);
  else if(scenario==='closed') await assert.rejects(execute,/left QA/);
  else if(scenario==='refusal') await assert.rejects(execute,/refused/);
  else await execute();
  assert.equal(calls,['success','other-base','after','closed','refusal','refused-twice'].includes(scenario)?1:0);
  assert.equal(posts,['success','other-base','refused-twice'].includes(scenario)?1:0);
})().catch(err=>{console.error(err.message);process.exitCode=1;});

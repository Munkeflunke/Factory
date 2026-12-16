const assert = require('node:assert/strict');
const fs = require('node:fs');
const flow = require('../n8n/workflows/01-refine-issues.json');
const params = name => flow.nodes.find(n=>n.name===name).parameters;
const prompt = fs.readFileSync(__dirname+'/../examples/factory/refinement-prompt.md','utf8').replace(/\r/g,'').trim();
const url = 'https://pokeapi.co/api/v2/pokemon/4/';
const page = 'https://pokeapi.co/docs/v2/';
for (const [source,ai,validator] of [
  ['Check public issue links','Refine with one bounded AI step','Validate refinement output'],
  ['Check public discussion links','Refine human discussion','Validate discussion refinement']
]) {
  const issue = {number:6,title:'Example',body:'Read '+url,discussion:'Feedback '+page,priorLabels:['Ideas']};
  const kind=source.includes('discussion')?'discussion':'issue';
  const select=Function('$',params('Select public '+kind+' URLs').jsCode);
  const collect=Function('$','$input',params(source).jsCode);
  const run=body=>select(()=>({first:()=>({json:{body}})}));
  const bad=['http://pokeapi.co/api/v2/pokemon/4/', 'https://localhost/', 'https://pokeapi.co@evil.invalid/',
             url+'?key=x','https://raw.githubusercontent.com/user/repo/main/secret'];
  assert.deepEqual(run(bad.join(' ')),[{json:{url:''}}]);
  assert.equal(run([1,2,3,4,5].map(i=>url.replace('4',i)).join(' ')).length,4);
  const sample=(body,json)=>collect(()=>({all:()=>run(body)}),{all:()=>[{json}]})[0].json.samples;
  assert.deepEqual(sample('',{}),[]);
  assert.equal(sample(url,{statusCode:302})[0].status,'unverified');
  assert.equal(sample(url,{error:'network'})[0].status,'unverified');
  const samples=sample(url,{statusCode:200,headers:{'content-type':'application/json'},data:'{"name":"charmander"}'});
  const $ = name => ({first:()=>({json:name===source?{samples}:issue})});
  const evaluate = name => JSON.parse(Function('$','$json','$env','return '+params(name).jsonBody.slice(3,-2))($,{samples},{FACTORY_REFINEMENT_MODEL:'gpt-4.1-mini'}));
  const request = evaluate(ai);
  assert.equal(request.instructions,prompt);
  assert.match(request.input,/charmander/);
  assert.equal(request.max_tool_calls,1);
  assert.equal(request.tools[0].type,'web_search');
  assert.equal(request.tools[0].filters, undefined);  // gpt-4.1-mini refuses them.
  assert.equal(request.tool_choice,'auto');  // A verified sample needs no forced search.
  samples[0].status='unverified';
  assert.deepEqual(evaluate(ai).tool_choice,{type:'web_search'});
  samples[0].status=200;
  const spec = ['What to build','Why','Constraints','Acceptance criteria','Open questions','Dependencies']
    .map(h=>'## '+h+'\n'+(h==='Acceptance criteria'?'- [ ] Check https://example.com/a':'None')).join('\n');
  const text = JSON.stringify({specification_markdown:spec,blocking_questions:'None',advice:'Review'});
  const response = {status:'completed',output:[
    {type:'web_search_call',status:'completed',action:{sources:[page+'?utm_source=openai','https://bad.invalid/<script>'].map(url=>({type:'url',url}))}},
    {type:'message',content:[{type:'output_text',text}]}]};
  const result = Function('$','$json',params(validator).jsCode)($,response)[0].json;
  assert.ok(result.body.includes('GET 200 <'+url+'>'));
  assert.ok(result.body.includes('Web page, not tested <'+page+'>'));
  assert.ok(!result.body.includes('bad.invalid'));
  assert.ok(result.body.includes('- [ ] Check example.com/a'));  // Links in criteria would block the review.
  assert.ok(result.body.endsWith('<!-- factory-refined -->'));
}

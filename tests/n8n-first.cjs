// Disposable n8n, isolated network. Only loopback fixtures can be called.
const fs=require('node:fs'), http=require('node:http'), assert=require('node:assert/strict');
const flow=require('/workflows/01-refine-issues.json');
assert.equal(flow.active,false);
for(const node of flow.nodes){
  if(node.type.endsWith('scheduleTrigger'))Object.assign(node,{type:'n8n-nodes-base.manualTrigger',typeVersion:1,parameters:{}});
  const p=node.parameters;
  if(!p.url)continue;
  p.url=p.url.replace(/https:\/\/api\.(github|openai)\.com|http:\/\/host\.docker\.internal:8787/,'http://127.0.0.1:9911');
  assert.match(p.url,/^=?http:\/\/127\.0\.0\.1:9911\//);
  p.authentication='none';
}
fs.writeFileSync('/tmp/fixture.json',JSON.stringify(flow));
const issue={number:1,title:'Example',body:'Fixture',state:'open',labels:[{name:'Ideas'},{name:'Keep'}],user:{login:'human'}};
let claims=0,calls=0,posts=0,writes=0;
function reply(method,path,body){
  if(path==='/issues')return [issue];
  if(path==='/issues/comments')return [];
  if(path==='/v1/refinements/first'){
    assert.deepEqual(body,{number:1,author:'human',repository:'owner/repo',model:'gpt-4.1-mini'});
    return {reserved:++claims===1};
  }
  if(path==='/issues/1/labels'){
    assert.equal(method,'PUT');
    assert.deepEqual(body,['Keep',++writes===1?'Refining':'Ready for approval']);
    if(writes===2){
      assert.deepEqual([claims,calls,posts],[1,1,1]);
      fs.writeFileSync('/tmp/passed','One reservation, one model request, one comment, preserved unrelated label.\n');
    }
    return body.map(name=>({name}));
  }
  if(path==='/v1/responses'){
    calls++;
    assert.equal(body.max_output_tokens,2000);
    assert.equal(body.store,false);
    const spec=['What to build','Why','Constraints','Acceptance criteria','Open questions','Dependencies']
      .map(h=>'## '+h+'\n'+(h==='Acceptance criteria'?'- [ ] Check the result':'None')).join('\n');
    return {status:'completed',output:[{content:[{type:'output_text',text:JSON.stringify({
      specification_markdown:spec,blocking_questions:'None',advice:'None'})}]}]};
  }
  if(path==='/issues/1/comments'){
    assert.equal(method,'POST');
    assert.ok(body.body.endsWith('<!-- factory-refined -->'));
    posts++;
    return {id:123};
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

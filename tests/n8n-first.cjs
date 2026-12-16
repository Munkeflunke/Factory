// Disposable n8n. Only loopback fixtures unless explicitly testing public GETs.
const fs=require('node:fs'), http=require('node:http'), assert=require('node:assert/strict');
const live=process.env.TEST_PUBLIC_LINKS==='1';
const flow=require('/workflows/01-refine-issues.json');
assert.equal(flow.active,false);
for(const node of flow.nodes){
  if(node.type.endsWith('scheduleTrigger'))Object.assign(node,{type:'n8n-nodes-base.manualTrigger',typeVersion:1,parameters:{}});
  const p=node.parameters;
  if(!p.url)continue;
  if(node.name.startsWith('Fetch public ')){
    assert.equal(p.authentication,'none');
    assert.equal(p.options.redirect.redirect.followRedirects,false);
    if(!live)p.url='http://127.0.0.1:9911/example';
    continue;
  }
  p.url=p.url.replace(/https:\/\/api\.(github|openai)\.com|http:\/\/host\.docker\.internal:8787/,'http://127.0.0.1:9911');
  assert.match(p.url,/^=?http:\/\/127\.0\.0\.1:9911\//);
  p.authentication='none';
}
fs.writeFileSync('/tmp/fixture.json',JSON.stringify(flow));
const issue={number:1,title:'Example',body:'Show recent earthquakes',state:'open',labels:[{name:'Ideas'},{name:'Keep'}],user:{login:'human'}};
const urls=['https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson','https://openlibrary.org/search.json?q=tolkien','https://api.open-meteo.com/v1/forecast?latitude=56.16&longitude=10.2&daily=temperature_2m_max'];
const expected=live?/temperature_2m_max/:/Fixture place/;
let claims=0,calls=0,posts=0,writes=0;
function reply(method,path,body){
  if(path==='/issues')return [issue];
  if(path==='/issues/comments')return [];
  if(path==='/example')return {place:'Fixture place',id:4};
  if(path==='/v1/refinements/first'){
    assert.deepEqual(body,{number:1,author:'human',repository:'owner/repo',model:'gpt-4.1-mini'});
    return {reserved:++claims===1};
  }
  if(path==='/issues/1/labels'){
    assert.equal(method,'PUT');
    assert.deepEqual(body,['Keep',++writes===1?'Refining':'Ready for approval']);
    if(writes===2){
      assert.deepEqual([claims,calls,posts],[1,3,1]);
      fs.writeFileSync('/tmp/passed','One reservation, two research rounds, one refinement, one comment, preserved unrelated label.\n');
    }
    return body.map(name=>({name}));
  }
  if(path==='/v1/responses'){
    calls++;
    assert.equal(body.store,false);
    if(calls<3){
      if(calls===2)assert.match(body.input,expected);
      return {status:'completed',output:[{content:[{type:'output_text',text:JSON.stringify({urls:calls===1?urls:[],notes:'Fixture notes'})}]}]};
    }
    assert.equal(body.max_output_tokens,4000);
    assert.match(body.input,expected);
    assert.match(body.input,/Fixture notes/);
    const spec=['What to build','Why','Constraints','Acceptance criteria','Open questions','Dependencies']
      .map(h=>'## '+h+'\n'+(h==='Acceptance criteria'?'- [ ] Check the result':'None')).join('\n');
    return {status:'completed',output:[{content:[{type:'output_text',text:JSON.stringify({
      specification_markdown:spec,blocking_questions:'None',advice:'None'})}]}]};
  }
  if(path==='/issues/1/comments'){
    assert.equal(method,'POST');
    assert.ok(body.body.endsWith('<!-- factory-refined -->'));
    assert.equal(body.body.match(/answered 200/g)?.length,urls.length);
    assert.match(body.body,expected);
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

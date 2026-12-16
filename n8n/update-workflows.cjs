// Runs inside the n8n container. Updates parameters, adds nodes and keeps saved credentials.
const fs = require('node:fs'), crypto = require('node:crypto'), assert = require('node:assert/strict');
const {DatabaseSync} = require('node:sqlite');
const [action, folder] = process.argv.slice(2);
const db = new DatabaseSync('/home/node/.n8n/database.sqlite', {readOnly: true});
const host = url => String(url).replace(/^=/, '').match(/^https?:\/\/[^/{]+/)?.[0];
const output = folder + '/update.json';
if (action === 'prepare') {
  const updates = [];
  for (const file of ['01-refine-issues.json', '05-collect-runner-results.json', '06-review-pull-requests.json']) {
    const local = JSON.parse(fs.readFileSync(folder + '/' + file, 'utf8'));
    const rows = db.prepare('select * from workflow_entity where name=?').all(local.name);
    assert.equal(rows.length, 1, 'Expected one saved copy of ' + local.name);
    const saved = JSON.parse(rows[0].nodes);
    const added = local.nodes.filter(n => !saved.some(s => s.name === n.name));
    assert.equal(saved.length + added.length, local.nodes.length, 'A saved node is missing from the file: ' + local.name);
    // A new node may never bring a credential. It can only reuse the one a saved node sends to the same fixed address.
    for (const node of added) {
      assert.ok(!node.credentials, 'New node brings a credential: ' + node.name);
      if ((node.parameters.authentication || 'none') === 'none') continue;
      const twin = saved.find(s => s.credentials && s.type === node.type && s.parameters.url === node.parameters.url &&
        ['method', 'authentication', 'genericAuthType', 'nodeCredentialType'].every(k => s.parameters[k] === node.parameters[k]));
      assert.ok(twin && /^https:\/\/[^{}]+$/.test(node.parameters.url), 'New node needs a credential: ' + node.name);
      node.credentials = twin.credentials;
    }
    const changed = added.map(n => n.name + ' (new)');
    try { assert.deepEqual(JSON.parse(rows[0].connections), local.connections); } catch { changed.push('connections'); }
    const nodes = saved.map(node => {
      const next = local.nodes.find(n => n.name === node.name);
      assert.equal(next.type, node.type);
      // A credential must never follow a request to a different server.
      assert.equal(host(next.parameters.url), host(node.parameters.url), 'Host changed: ' + node.name);
      try { assert.deepEqual(next.parameters, node.parameters); } catch { changed.push(node.name); }
      if ((next.onError || null) !== (node.onError || null)) changed.push(node.name + ' (errors)');
      const {onError, ...rest} = node;
      return {...rest, parameters: next.parameters, ...(next.onError ? {onError: next.onError} : {})};
    }).concat(added);
    console.log(local.name + ': ' + (changed.length ? 'update ' + changed.join(', ') : 'already current'));
    updates.push({...local, id: rows[0].id, active: false, versionId: crypto.randomUUID(), nodes,
      settings: JSON.parse(rows[0].settings || '{}')});
  }
  fs.writeFileSync(output, JSON.stringify(updates), {mode: 0o600});
  fs.writeFileSync(folder + '/ids', updates.map(u => u.id).join('\n'));
} else if (action === 'verify') {
  for (const flow of JSON.parse(fs.readFileSync(output, 'utf8'))) {
    const row = db.prepare('select w.active, w.versionId=w.activeVersionId as current, h.nodes, h.connections ' +
      'from workflow_entity w join workflow_history h on h.versionId=w.activeVersionId where w.id=?').get(flow.id);
    assert.ok(row?.active && row.current, 'Not published: ' + flow.name);
    assert.deepEqual(JSON.parse(row.nodes), flow.nodes);
    assert.deepEqual(JSON.parse(row.connections), flow.connections);
    for (const node of flow.nodes.filter(n => n.credentials))
      for (const c of Object.values(node.credentials))
        assert.ok(db.prepare('select 1 from credentials_entity where id=?').get(c.id), 'Missing credential: ' + node.name);
    console.log('Verified ' + flow.name);
  }
  const active = db.prepare("select name from workflow_entity where active=1 and name like 'Factory%' order by name").all();
  assert.equal(active.length, 5, 'Expected five active Factory workflows');
  assert.ok(!active.some(w => w.name.includes('Manual Dispatch')));
  console.log('Five workflows active, manual dispatch off');
} else throw Error('Use prepare or verify');
db.close();

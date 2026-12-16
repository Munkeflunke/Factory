const assert = require("node:assert/strict");
const {publish} = require("../runner/preview.cjs");
const data = {pr:42, sha:"a".repeat(40), images:Array(3).fill("/9j/2f/Z")};

(async () => {
  for (const existing of [false, true]) {
    const calls = [];
    const api = async (path, body, method) => {
      calls.push({path, body, method});
      if (path.startsWith("matching-refs/")) return existing ?
        [{ref:"refs/heads/factory-evidence",object:{sha:"parent"}}] : [];
      if (path === "commits/parent") return {tree:{sha:"prior"}};
      return {sha:path};
    };
    assert.equal(await publish(data, api), "commits");
    const tree = calls.at(-3).body;
    assert.equal(tree.base_tree, existing ? "prior" : undefined);
    assert.deepEqual(tree.tree.map(x => x.path), ["desktop","interaction","phone"].map(
      name => "pr-42/" + data.sha + "/" + name + ".jpg"));
    assert.deepEqual(calls.at(-2).body.parents, existing ? ["parent"] : []);
    assert.deepEqual(calls.at(-1), existing ?
      {path:"refs/heads/factory-evidence",body:{sha:"commits",force:false},method:"PATCH"} :
      {path:"refs",body:{ref:"refs/heads/factory-evidence",sha:"commits"},method:undefined});
  }
  for (const change of [{pr:-1}, {sha:"../"}, {images:["bad","bad","bad"]}]) {
    await assert.rejects(publish({...data,...change}, assert.fail), assert.AssertionError);
  }
})().catch(err => {console.error(err); process.exitCode = 1;});

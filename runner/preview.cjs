"use strict";
// Trusted runner only. Neither paths nor Markdown come from the model.
const {github, issueToken} = require("./github-app.cjs");
const assert = require("node:assert/strict");
const files = ["desktop", "interaction", "phone"];
const branch = "heads/factory-evidence";

async function publish({pr, sha, images}, api) {
  assert(Number.isSafeInteger(pr) && pr > 0);
  assert.match(sha, /^[0-9a-f]{40}$/);
  assert(Array.isArray(images) && images.length === files.length);
  for (const image of images) {
    assert(typeof image === "string" && image.length <= 4000000);
    const bytes = Buffer.from(image, "base64");
    assert(bytes.toString("base64") === image && bytes.length > 4 &&
      bytes.readUInt16BE() === 0xffd8 && bytes.readUInt16BE(bytes.length-2) === 0xffd9);
  }
  const refs = await api("matching-refs/" + branch);
  const parent = refs.find(r => r.ref === "refs/" + branch)?.object.sha;
  const base = parent ? (await api("commits/" + parent)).tree.sha : null;
  const tree = [];
  for (const [i, content] of images.entries()) {
    const blob = await api("blobs", {encoding:"base64", content});
    tree.push({path:"pr-" + pr + "/" + sha + "/" + files[i] + ".jpg",
               mode:"100644", type:"blob", sha:blob.sha});
  }
  const snapshot = await api("trees", base ? {tree, base_tree:base} : {tree});
  if (base === snapshot.sha) return parent;
  const commit = await api("commits", {tree:snapshot.sha, parents:parent ? [parent] : [],
    message:"Browser screenshots for PR " + pr + " at " + sha});
  if (parent) await api("refs/" + branch, {sha:commit.sha, force:false}, "PATCH");
  else await api("refs", {ref:"refs/" + branch, sha:commit.sha});
  return commit.sha;
}

module.exports = {publish};
if (require.main === module) {
  (async () => {
    const data = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
    const token = await issueToken();
    const id = await publish(data, (path, body, method) =>
      github("repos/Munkeflunke/Factory/git/" + path, token, body, method));
    process.stdout.write(id);
  })().catch(() => { process.exitCode = 1; });
}

"use strict";
// Trusted Windows runner only. Keep the signing key outside the task checkout.
const {execFileSync} = require("node:child_process");
const {sign} = require("node:crypto");
const {join} = require("node:path");
const assert = require("node:assert/strict");

function readKey() {
  const script = [
    "$ErrorActionPreference='Stop'",
    "$path=Join-Path $env:LOCALAPPDATA 'Factory/runner/github-app.dpapi'",
    "$secret=Get-Content -LiteralPath $path | ConvertTo-SecureString",
    "[Console]::Write([Net.NetworkCredential]::new('', $secret).Password)"
  ].join("; ");
  return execFileSync(join(process.env.SystemRoot, "System32/WindowsPowerShell/v1.0/powershell.exe"),
    ["-NoProfile", "-NonInteractive", "-Command", script],
    {encoding:"utf8", windowsHide:true, stdio:["ignore","pipe","ignore"]});
}

async function github(path, token, body, method = body ? "POST" : "GET") {
  const response = await fetch("https://api.github.com/" + path, {
    headers: {Authorization:"Bearer " + token, "Content-Type":"application/json",
              "User-Agent":"Factory-runner", Accept:"application/vnd.github+json"},
    method, body:JSON.stringify(body),
    redirect:"error", signal:AbortSignal.timeout(15000)
  });
  if (!response.ok) throw Error("GitHub status " + response.status);
  return response.json();
}

async function issueToken(verifyScope = false, readOnly = false) {
  const now = Math.floor(Date.now()/1000);
  const encode = obj => Buffer.from(JSON.stringify(obj)).toString("base64url");
  const payload = encode({alg:"RS256",typ:"JWT"}) + "." +
    encode({iat:now-60,exp:now+540,iss:"6213801"});
  const jwt = payload + "." + sign("RSA-SHA256",Buffer.from(payload),readKey()).toString("base64url");
  const path = "app/installations/192862867";
  const installation = await github(path,jwt);
  assert.equal(installation.account.login,"Munkeflunke");
  assert.equal(installation.repository_selection,"selected");
  assert.equal(installation.app_slug,"munkeflunke-factory-agent");
  assert.deepEqual(installation.permissions,{metadata:"read",issues:"write",contents:"write",pull_requests:"write"});
  if (verifyScope) {
    const read = await github(path+"/access_tokens",jwt,{permissions:{metadata:"read"}});
    const scope = await github("installation/repositories",read.token);
    assert.equal(scope.total_count,1);
    assert.equal(scope.repositories[0].full_name,"Munkeflunke/Factory");
    return scope.repositories[0].full_name;
  }
  const result = await github(path+"/access_tokens",jwt,{
    repositories:["Factory"],permissions:readOnly ? {issues:"read",pull_requests:"read"} : {contents:"write"}
  });
  assert.equal(result.repositories.length,1);
  assert.equal(result.repositories[0].full_name,"Munkeflunke/Factory");
  if (readOnly) {
    assert.equal(result.permissions.issues,"read");
    assert.equal(result.permissions.pull_requests,"read");
    assert.ok(!Object.values(result.permissions).includes("write"));
  } else {
    assert.equal(result.permissions.contents,"write");
  }
  assert.ok(result.token);
  return result.token;
}
module.exports = {readKey,issueToken,github};
if (require.main === module && !process.stdout.isTTY && process.argv[2] === "--runner-pipe") {
  issueToken(false, process.argv[3] === "--read-only").then(token => process.stdout.write(token)).catch(() => {process.exitCode=1;});
}

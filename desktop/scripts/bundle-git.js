// Bundle Git for Windows' portable Git beside the Windows CLI: bash for the agent's tool, the workbench terminal and
// `git` for undo snapshots, with no separate Git installation needed. The archive is pinned by version and SHA-256;
// FREEHAND_GIT_ARCHIVE points at a local copy of the same archive instead of downloading it.
"use strict";
const { spawnSync } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const VERSION = "2.56.1.2";
const ARCHIVE = `PortableGit-${VERSION}-64-bit.7z.exe`;
const URL = `https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/${ARCHIVE}`;
const SHA256 = "61c3b2828a05e801c8b0f70abfd6df3d8af8c25dfd117d96aadb28f6f326f391";
const desktop = path.resolve(__dirname, "..");
const cache = path.join(desktop, ".cache");
const target = path.join(desktop, "runtime", "freehand", "git");
const staging = path.join(desktop, "runtime", ".git-staging");

// Left out on purpose: editors, Perl, GnuPG, docs, locales, GUI/credential/LFS helpers; what bash and git need for
// commands, pipes, snapshots, HTTPS remotes and the workbench terminal stays.
const PRUNE = [
  "LICENSE.txt", "README.portable", "git-bash.exe", "git-cmd.exe", "mingw64",
  "usr/share/vim", "usr/share/nano", "usr/share/mintty", "usr/share/perl5", "usr/share/gtk-doc",
  "usr/share/gnupg", "usr/share/licenses", "usr/share/misc", "usr/lib/perl5", "usr/lib/gnupg",
  "ucrt64/doc", "ucrt64/share/doc", "ucrt64/share/antiword", "ucrt64/share/git-gui", "ucrt64/share/zoneinfo",
  "usr/bin/vim.exe", "usr/bin/vimtutor", "usr/bin/vimtutor.exe", "usr/bin/view.exe", "usr/bin/rvim.exe",
  "usr/bin/rview.exe", "usr/bin/vimdiff.exe", "usr/bin/ex.exe", "usr/bin/mintty.exe", "usr/bin/nano.exe",
  "usr/bin/perl.exe", "usr/bin/perl5.44.0.exe", "usr/bin/msys-perl5_44.dll", "usr/bin/rebase.exe",
  "usr/bin/rebaseall", "usr/bin/ssh-pageant.exe",
  "usr/bin/gpg.exe", "usr/bin/gpgv.exe", "usr/bin/gpgconf.exe", "usr/bin/gpg-agent.exe",
  "usr/bin/gpg-connect-agent.exe", "usr/bin/gpg-card.exe", "usr/bin/gpg-error.exe", "usr/bin/gpg-mail-tube.exe",
  "usr/bin/gpg-wks-client.exe", "usr/bin/gpg-wks-server.exe", "usr/bin/gpgparsemail.exe", "usr/bin/gpgscm.exe",
  "usr/bin/gpgsm.exe", "usr/bin/gpgsplit.exe", "usr/bin/gpgtar.exe", "usr/bin/dirmngr.exe",
  "usr/bin/dirmngr-client.exe", "usr/bin/pinentry.exe", "usr/bin/pinentry-w32.exe",
  "ucrt64/bin/git-credential-manager.exe", "ucrt64/bin/git-lfs.exe", "ucrt64/bin/libSkiaSharp.dll",
  "ucrt64/bin/av_libglesv2.dll", "ucrt64/bin/scalar.exe", "ucrt64/bin/msalruntime.dll",
  "ucrt64/bin/libHarfBuzzSharp.dll", "ucrt64/bin/tcl86.dll", "ucrt64/bin/tk86.dll", "ucrt64/bin/pdftotext.exe",
  "ucrt64/bin/docx-strip-pii.exe", "ucrt64/bin/docx2txt.exe", "ucrt64/bin/gitk", "ucrt64/bin/tclsh.exe",
  "ucrt64/bin/tclsh86.exe", "ucrt64/bin/antiword.exe", "ucrt64/bin/WhoUses.exe", "ucrt64/bin/create-shortcut.exe",
  "ucrt64/libexec/git-core/git-citool", "ucrt64/libexec/git-core/git-daemon.exe", "ucrt64/libexec/git-core/git-gui",
  "ucrt64/libexec/git-core/git-gui--askpass", "ucrt64/libexec/git-core/git-gui--askyesno",
  "ucrt64/libexec/git-core/git-gui.tcl", "ucrt64/libexec/git-core/git-http-backend.exe",
  "ucrt64/libexec/git-core/git-http-fetch.exe", "ucrt64/libexec/git-core/git-http-push.exe",
  "ucrt64/libexec/git-core/git-imap-send.exe", "ucrt64/libexec/git-core/git-remote-ftp.exe",
  "ucrt64/libexec/git-core/git-remote-ftps.exe", "ucrt64/libexec/git-core/scalar.exe",
  "ucrt64/libexec/git-core/dlls-copied.exe", "ucrt64/libexec/git-core/libSkiaSharp.dll",
  "ucrt64/libexec/git-core/libHarfBuzzSharp.dll", "ucrt64/libexec/git-core/av_libglesv2.dll",
  "ucrt64/libexec/git-core/msalruntime.dll", "ucrt64/libexec/git-core/tcl86.dll", "ucrt64/libexec/git-core/tk86.dll",
  "ucrt64/libexec/git-core/mergetools",
];

function sha256(file) {
  const hash = crypto.createHash("sha256");
  const fd = fs.openSync(file, "r");
  try {
    const buffer = Buffer.alloc(1 << 20);
    let count;
    while ((count = fs.readSync(fd, buffer, 0, buffer.length, null)) > 0) hash.update(buffer.subarray(0, count));
  } finally {
    fs.closeSync(fd);
  }
  return hash.digest("hex");
}

async function archivePath() {
  const local = process.env.FREEHAND_GIT_ARCHIVE;
  if (local) {
    const digest = sha256(local);
    if (digest !== SHA256) throw new Error(`FREEHAND_GIT_ARCHIVE has SHA-256 ${digest}; expected ${SHA256}`);
    return local;
  }
  fs.mkdirSync(cache, { recursive: true });
  const archive = path.join(cache, ARCHIVE);
  if (fs.existsSync(archive) && sha256(archive) === SHA256) return archive;
  console.log(`Downloading ${ARCHIVE} (${URL})`);
  const response = await fetch(URL, { redirect: "follow" });
  if (!response.ok) throw new Error(`Downloading ${ARCHIVE} failed: HTTP ${response.status}`);
  const data = Buffer.from(await response.arrayBuffer());
  const digest = crypto.createHash("sha256").update(data).digest("hex");
  if (digest !== SHA256) throw new Error(`Unauthorized ${ARCHIVE}: SHA-256 ${digest}, expected ${SHA256}`);
  fs.writeFileSync(`${archive}.tmp`, data);
  fs.renameSync(`${archive}.tmp`, archive);
  return archive;
}

function verify(dir) {
  const bash = path.join(dir, "bin", "bash.exe");
  if (!fs.existsSync(bash)) throw new Error("Bundled Git Bash is missing bin/bash.exe");
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "freehand-git-home-"));
  const repo = fs.mkdtempSync(path.join(os.tmpdir(), "freehand-git-repo-"));
  try {
    const script = [
      "set -e",
      "git --version",
      "git init -q .",
      "printf 'hi\\n' > a.txt && git add a.txt && git -c user.name=t -c user.email=t@t commit -qm one",
      "test -z \"$(git status --porcelain)\"",
      "command -v sed >/dev/null && command -v awk >/dev/null && command -v grep >/dev/null && command -v find >/dev/null",
      "printf 'bash-ok\\n'",
    ].join(" && ");
    const result = spawnSync(bash, ["-lc", script], {
      cwd: repo, env: { ...process.env, HOME: home, TERM: "dumb" }, encoding: "utf8",
    });
    if (result.error) throw result.error;
    if (result.status !== 0 || !result.stdout.includes("bash-ok")) {
      throw new Error(`Bundled Git Bash check failed: ${(result.stdout || "") + (result.stderr || "")}`);
    }
  } finally {
    fs.rmSync(home, { recursive: true, force: true });
    fs.rmSync(repo, { recursive: true, force: true });
  }
}

async function main() {
  if (process.platform !== "win32") {
    console.log("bundle-git: Git Bash is only bundled on Windows; skipped.");
    return;
  }
  const archive = await archivePath();
  fs.rmSync(staging, { recursive: true, force: true });
  fs.mkdirSync(staging, { recursive: true });
  const extract = spawnSync(archive, [`-o${staging}`, "-y"], { stdio: "inherit" });
  if (extract.error) throw extract.error;
  if (extract.status !== 0) throw new Error(`PortableGit extraction failed (${extract.status})`);
  for (const relative of PRUNE) fs.rmSync(path.join(staging, relative), { recursive: true, force: true });
  fs.rmSync(target, { recursive: true, force: true });
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.renameSync(staging, target);
  verify(target);
  console.log(`Bundled Git Bash ${VERSION} at ${path.relative(desktop, target)}`);
}

main().catch((error) => { console.error(error.message || error); process.exitCode = 1; });

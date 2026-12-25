"use strict";
const $ = (id) => document.getElementById(id),
  $$ = (q) => Array.from(document.querySelectorAll(q));
let lang = navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en";
try {
  lang = localStorage.getItem("rr-language") || lang;
} catch {}
const t = (en, zh) => (lang === "zh" ? zh : en);
const token = new URLSearchParams(location.hash.slice(1)).get("token") || "";
let active = null,
  selected = 0,
  offset = 0,
  busy = false,
  thumbNonce = 0,
  lastCmd = "",
  pending = null,
  ongoing = null;
let demoActive = false,
  watchTimer = null,
  checkedTime = null;
const CHUNK = 144,
  fields = [
    "folder",
    "pattern",
    "start",
    "end",
    "width",
    "height",
    "settle_seconds",
    "seconds_per_frame",
  ];
const labels = {
  valid: ["Healthy", "完整"],
  missing: ["Missing", "缺失"],
  corrupt: ["Damaged", "损坏"],
  busy: ["Busy", "写入中"],
  unverified: ["Unverified", "未验证"],
  mismatch: ["Size mismatch", "尺寸不符"],
};
function status(s) {
  return labels[s] ? t(...labels[s]) : String(s);
}
function bytes(n) {
  if (n == null || !Number.isFinite(+n)) return "—";
  let q = Math.max(0, +n),
    i = 0;
  const u = ["B", "KiB", "MiB", "GiB", "TiB"];
  while (q >= 1024 && i < u.length - 1) {
    q /= 1024;
    i++;
  }
  return (
    q.toLocaleString(undefined, { maximumFractionDigits: i ? 1 : 0 }) +
    " " +
    u[i]
  );
}
function eta(n) {
  if (n == null || !Number.isFinite(+n)) return "—";
  let s = Math.ceil(+n);
  if (s < 60) return s + "s";
  if (s < 3600) return Math.floor(s / 60) + "m " + (s % 60) + "s";
  return Math.floor(s / 3600) + "h " + Math.floor((s % 3600) / 60) + "m";
}
function nums(a) {
  let out = [],
    xs = [...(a || [])].sort((x, y) => x - y);
  for (let i = 0; i < xs.length; i++) {
    let j = i;
    while (j + 1 < xs.length && xs[j + 1] === xs[j] + 1) j++;
    out.push(i === j ? String(xs[i]) : String(xs[i]) + "–" + xs[j]);
    i = j;
  }
  return out.join(", ");
}
function notify(text = "", cls = "") {
  let n = $("message");
  n.textContent = text;
  n.className = "banner " + cls;
  n.hidden = !text;
}
function clearPlan() {
  pending = null;
  $("approveBox").hidden = true;
  $("ackPlan").checked = false;
  $("apply").disabled = true;
}
function result(text = "", cmd = "") {
  clearPlan();
  $("result").hidden = !text;
  $("resultText").textContent = text;
  $("cmd").textContent = cmd;
  $("cmd").hidden = !cmd;
  $("copy").hidden = !cmd;
  lastCmd = cmd;
}
function lock(b) {
  busy = b;
  for (const el of [
    $("demo"),
    $("readScene"),
    $("useScene"),
    $("doctor"),
    $("detect"),
    $("scan"),
    ...$$(".pick"),
    ...$$(".needs"),
  ])
    el.disabled =
      busy ||
      !!ongoing ||
      !token ||
      (el.classList.contains("needs") && !active);
  for (const id of [
    ...fields,
    "trusted",
    "project",
    "scene",
    "blender",
    "device",
    "reserve",
    "source",
    "output",
    "fps",
    "skip",
    "hold",
    "alternate",
    "parent",
    "copyReserve",
    "patterns",
    "drive",
    "diskFloor",
    "embed",
  ])
    $(id).disabled = busy || !!ongoing;
  document.body.setAttribute("aria-busy", String(b));
}
function translate() {
  document.documentElement.lang = lang;
  sceneSummary();
  fileExample();
  $$("[data-en]").forEach((el) => (el.textContent = el.dataset[lang]));
  $("lang").textContent = t("中文", "English");
  $("lang").setAttribute("aria-label", t("Switch to Chinese", "切换至英文"));
  if (active) draw(!busy && !ongoing);
  else {
    if (!token)
      notify(
        t(
          "Open the private URL printed by the local launcher. This page alone has no file access.",
          "请打开本机终端输出的专属链接。直接打开此页面没有文件访问权限。",
        ),
        "error",
      );
    lock(busy);
  }
}
$("lang").onclick = () => {
  lang = lang === "en" ? "zh" : "en";
  try {
    localStorage.setItem("rr-language", lang);
  } catch {}
  translate();
};
async function api(action, d) {
  let res = await fetch("/api/" + action, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-RR-Token": token },
    body: JSON.stringify(d),
  });
  let json = await res.json();
  if (!res.ok) {
    let err = Error(json.error || String(res.status));
    err.status = res.status;
    throw err;
  }
  return json;
}
async function run(message, fn) {
  if (busy) return;
  lock(true);
  notify(message, "pending");
  try {
    await fn();
    notify();
  } catch (e) {
    notify(humanError(e.message || String(e)), "error");
  } finally {
    lock(false);
  }
}
function humanError(message) {
  if (lang !== "zh") return message;
  const help = [
    [
      /empty destination|non-nested|different transfer/i,
      "请选择另一处空目录，续传请选原换盘目标。",
    ],
    [
      /destination conflicts/i,
      "目标目录已有不同内容的帧，已停止，未覆盖任何文件。",
    ],
    [/Review busy/i, "存在写入中、尺寸不符或无法验证的帧，请核对后重扫。"],
    [
      /Frame folder|absolute folder|scandir/i,
      "请选择实际存在的帧目录，使用完整路径。",
    ],
    [/existing .blend|saved .blend/i, "请先选择可信的 Blender 工程。"],
    [/exists; choose|already exists/i, "目标文件已存在，请换一个新名字。"],
    [
      /available space|insufficient|reserve reached/i,
      "磁盘空间不足，请清理空间或另选磁盘。",
    ],
    [/No verified source/i, "以下帧尚未补齐，请检查替代帧目录或继续补渲。"],
    [/FFmpeg/i, "请检查 FFmpeg 安装、编码器和输出路径。"],
    [
      /CUDA|OPTIX/i,
      "当前设备预检失败，请检查驱动与 Blender 支持，或改选 CPU。",
    ],
    [/Blender was not found/i, "未找到 Blender，请在设备选项中填写程序路径。"],
    [/No valid|valid first frame/i, "首帧不可用，请调整起始帧或选择跳过断帧。"],
    [/pattern|filename|group of/i, "请核对文件名模板，例如 shot_####.png。"],
    [/operation is in progress/i, "当前操作尚未完成，请稍后重试。"],
    [/changed|stale/i, "文件或计划已变化，请重新扫描。"],
  ];
  const hint = help.find(([re]) => re.test(message));
  return hint ? hint[1] + " · " + message : message;
}
function read() {
  return Object.fromEntries(fields.map((k) => [k, $(k).value]));
}
function showReport(obj, keepFrame = false) {
  let prior =
    keepFrame && active ? active.report.frames[selected]?.number : null;
  $("jobBox").hidden = true;
  clearScene();
  active = obj;
  $("receipt").hidden = !obj.has_receipt;
  if (!keepFrame) $("embed").checked = false;
  $("verified").textContent = "";
  $("continueDrive").hidden = true;
  checkedTime = new Date();
  for (let k of fields) {
    if (k in obj.controls) $(k).value = obj.controls[k] ?? "";
  }
  fileExample();
  selected = Math.max(
    0,
    obj.report.frames.findIndex((f) =>
      prior != null ? f.number === prior : f.status === "valid",
    ),
  );
  offset = CHUNK * Math.floor(selected / CHUNK);
  result();
  draw(true);
}
function stopWatch() {
  if (watchTimer) {
    clearInterval(watchTimer);
    watchTimer = null;
  }
  $("watch").checked = false;
}
$("watch").onchange = () => {
  if (!$("watch").checked) {
    stopWatch();
    return;
  }
  if (!active) {
    stopWatch();
    return;
  }
  if (watchTimer) clearInterval(watchTimer);
  watchTimer = setInterval(async () => {
    if (!active || ongoing) {
      stopWatch();
      return;
    }
    if (busy || pending || document.hidden) return;
    lock(true);
    try {
      showReport(await api("scan", { ...read(), watch: true }), true);
    } catch (e) {
      stopWatch();
      notify(t("Watch paused: ", "监控已暂停：") + e.message, "error");
    } finally {
      lock(false);
    }
  }, 30000);
};
function invalidate() {
  stopWatch();
  if (!active) return;
  clearPlan();
  active = null;
  updateDuration();
  thumbNonce++;
  $("inspection").hidden = true;
  $("summary").hidden = true;
  $("empty").hidden = false;
  $("good").textContent =
    $("repair").textContent =
    $("eta").textContent =
    $("mapMeta").textContent =
      "—";
  $("denom").textContent = "";
  $("lock").hidden = false;
  $("result").hidden = true;
  lock(false);
  notify(
    t("Scan again to use the changed settings.", "设置已更改，请重新扫描。"),
    "pending",
  );
}
for (const id of fields) $(id).addEventListener("input", invalidate);
$("scanform").onsubmit = (e) => {
  e.preventDefault();
  run(t("Scanning and decoding frames…", "正在扫描并解码帧文件…"), async () =>
    showReport(await api("scan", read())),
  );
};
$("demo").onclick = () => {
  stopWatch();
  run(
    t(
      "Building a sample sequence on this computer…",
      "正在本机生成示例帧序列…",
    ),
    async () => {
      const sample = await api("demo", {});
      resetPaths();
      showReport(sample);
      $("patterns").hidden = $("observed").hidden = true;
      demoActive = true;
    },
  );
};
for (const el of $$(".pick"))
  el.onclick = () =>
    run(
      t("Select a local path in the file picker…", "请在本机选择文件或目录…"),
      async () => {
        let { path } = await api("choose", { kind: el.dataset.kind });
        if (path) {
          $(el.dataset.pick).value = path;
          $(el.dataset.pick).dispatchEvent(
            new Event("input", { bubbles: true }),
          );
        }
      },
    );
function draw(needStill) {
  $("lastChecked").textContent =
    t("Checked ", "上次检查 ") + (checkedTime?.toLocaleTimeString() || "—");
  const r = active.report,
    c = r.counts,
    e = r.estimates,
    fs = r.frames;
  $("empty").hidden = true;
  $("inspection").hidden = false;
  $("summary").hidden = false;
  $("lock").hidden = true;
  $("good").textContent = c.valid.toLocaleString();
  $("denom").textContent = "/ " + fs.length.toLocaleString();
  $("repair").textContent = r.repair_frames.length.toLocaleString();
  $("eta").textContent = eta(e.remaining_seconds);
  $("eta").title = e.time_basis || t("No estimate", "尚无估计");
  $("ranges").textContent =
    r.repair_ranges || t("No missing or damaged frames.", "无缺失或损坏帧。");
  $("space").textContent =
    bytes(e.remaining_bytes) +
    " " +
    t("needed", "预计需要") +
    "  /  " +
    bytes(e.free_bytes) +
    " " +
    t("free", "可用");
  $("space").title = e.space_basis || "";
  $("mapMeta").textContent =
    r.width && r.height ? r.width + " × " + r.height : "—";
  updateGuide(r);
  let warn = lang === "zh" ? [] : (r.warnings || []).slice(0, 6);
  if (lang === "zh" && c.busy + c.unverified + c.mismatch)
    warn.push("写入中、无法验证或尺寸不符的帧不会自动补渲，请先核对。");
  if (
    e.remaining_bytes != null &&
    e.free_bytes != null &&
    e.remaining_bytes > e.free_bytes
  )
    warn.unshift(
      t(
        "Estimated space exceeds free disk space.",
        "预计所需空间超过当前剩余空间。",
      ),
    );
  $("warnings").textContent = warn.join(" · ");
  $("legend").replaceChildren();
  for (let s of [
    "valid",
    "missing",
    "corrupt",
    "busy",
    "mismatch",
    "unverified",
  ]) {
    if (!(c[s] > 0)) continue;
    let el = document.createElement("span");
    el.dataset.status = s;
    el.append(
      document.createElement("i"),
      document.createTextNode(status(s) + " " + c[s]),
    );
    $("legend").append(el);
  }
  $("grid").replaceChildren();
  $("grid").classList.toggle("short", fs.length <= 24);
  let stop = Math.min(offset + CHUNK, fs.length);
  for (let i = offset; i < stop; i++) {
    let f = fs[i],
      b = document.createElement("button");
    b.type = "button";
    b.dataset.status = f.status;
    b.classList.toggle("selected", i === selected);
    if (fs.length <= 24) b.textContent = f.number;
    b.title = "#" + f.number + " · " + status(f.status);
    b.setAttribute("aria-label", b.title);
    b.setAttribute("aria-pressed", String(i === selected));
    b.onclick = () => select(i);
    $("grid").append(b);
  }
  $("page").textContent = offset + 1 + "–" + stop + " / " + fs.length;
  $("pagers").hidden = fs.length <= CHUNK;
  $("pgprev").disabled = offset === 0;
  $("pgnext").disabled = stop === fs.length;
  inspect(needStill);
}
function select(i) {
  if (!active || i < 0 || i >= active.report.frames.length) return;
  selected = i;
  offset = CHUNK * Math.floor(i / CHUNK);
  draw(true);
}
$("prev").onclick = () => select(selected - 1);
$("next").onclick = () => select(selected + 1);
$("pgprev").onclick = () => select(Math.max(0, offset - CHUNK));
$("pgnext").onclick = () => select(offset + CHUNK);
async function inspect(needStill) {
  let f = active.report.frames[selected];
  if (!f) return;
  $("prev").disabled = selected === 0;
  $("next").disabled = selected === active.report.frames.length - 1;
  $("frameName").textContent = f.name;
  $("frameStatus").dataset.status = f.status;
  $("frameStatus").textContent = status(f.status);
  $("frameBadge").textContent = "#" + f.number;
  $("frameDetail").textContent =
    (f.width && f.height ? f.width + " × " + f.height + " · " : "") +
    (f.bytes ? bytes(f.bytes) : "") +
    (f.reason && f.status !== "valid" ? " " + f.reason : "");
  if (!needStill) return;
  let ticket = ++thumbNonce;
  $("still").hidden = true;
  $("noStill").textContent =
    f.status === "valid" ? t("Loading…", "加载中…") : status(f.status);
  if (f.status !== "valid") return;
  try {
    let res = await api("thumbnail", {
      id: active.report_id,
      number: f.number,
    });
    if (ticket !== thumbNonce) return;
    $("still").src = res.image;
    $("still").hidden = false;
    $("noStill").textContent = "";
  } catch {
    if (ticket === thumbNonce)
      $("noStill").textContent = t("Thumbnail unavailable", "无可用缩略图");
  }
}
for (let el of $$("[data-tab]"))
  el.onclick = () => {
    for (let b of $$("[data-tab]")) {
      let selected = b === el;
      b.setAttribute("aria-selected", String(selected));
      $(b.dataset.tab).hidden = !selected;
    }
    result();
  };
$("preview").onclick = () =>
  run(
    t(
      "Encoding preview; originals stay untouched…",
      "正在编码预览，不修改任何原帧…",
    ),
    async () => {
      let x = await api("preview", {
        id: active.report_id,
        output: $("output").value,
        fps: $("fps").value,
        skip_gaps: $("skip").checked,
        hold_gaps: $("hold").checked,
      });
      result(
        t("Saved ", "已保存 ") +
          x.count +
          t(" output frames → ", " 帧视频 → ") +
          x.output +
          (x.skipped_ranges
            ? " · " +
              (x.mode === "hold"
                ? t("Held: ", "重复填充：")
                : t("Skipped: ", "跳过：")) +
              x.skipped_ranges
            : ""),
      );
    },
  );
function showConfirm(type, nonce, total) {
  stopWatch();
  if (!total || !nonce) return;
  pending = { type, nonce, total };
  $("approveBox").hidden = false;
  $("ackPlan").checked = false;
  $("apply").disabled = true;
  $("consent").textContent =
    type === "transfer"
      ? t(
          "I stopped all writers and checked both folders. Keep all source files.",
          "已停止写入并核对原盘和目标目录，保留所有原文件。",
        )
      : type === "assemble"
        ? t(
            "I checked the shot and folders. Create a separate copy.",
            "我已确认镜头与目录匹配，同意生成独立副本。",
          )
        : type === "recover"
          ? t(
              "I have stopped other renderers and verified this trusted project, scene, output folder and frame range.",
              "我已停止其他渲染进程，并确认这是对应原帧的可信工程、场景、目录与帧段。",
            )
          : t(
              "I checked both folders and the proposed frame numbers. Copy missing frames only.",
              "我已核对两个文件夹及计划帧号。仅复制缺失帧。",
            );
  $("apply").textContent =
    (type === "recover"
      ? t("Start recovery · ", "执行补渲 · ")
      : t("Copy approved frames · ", "执行已确认的复制 · ")) +
    total +
    t(" frames", " 帧");
}
for (let id of [
  "project",
  "blender",
  "scene",
  "device",
  "reserve",
  "source",
  "alternate",
  "parent",
  "copyReserve",
  "drive",
  "diskFloor",
])
  $(id).addEventListener("input", () => {
    if (pending || lastCmd) result();
  });
$("ackPlan").onchange = () =>
  ($("apply").disabled = !pending || !$("ackPlan").checked);
$("plan").onclick = () =>
  run(
    t(
      "Opening trusted project in Blender; checking settings and rescanning frames…",
      "正在用 Blender 读取可信工程，核对设置并重新扫描…",
    ),
    async () => {
      result();
      let x = await api("plan", {
          id: active.report_id,
          project: $("project").value,
          blender: $("blender").value,
          scene: $("scene").value,
          device: $("device").value,
          reserve_mib: $("reserve").value,
        }),
        m = x.meta;
      result(
        t("Dry run · ", "预检 · ") +
          m.scene +
          " · " +
          m.width +
          "×" +
          m.height +
          " · " +
          m.file_format +
          " · " +
          m.engine +
          " · " +
          t("step ", "步长 ") +
          m.frame_step +
          t(" · recover: ", " · 可补渲：") +
          (nums(x.targets) || "0") +
          t(" · held: ", " · 需人工核对：") +
          (nums(x.held) || "0") +
          " · " +
          t("free / reserve: ", "可用 / 预留：") +
          bytes(x.free) +
          " / " +
          bytes(x.reserve) +
          " · " +
          m.device_selection +
          " · " +
          t("estimated: ", "预计占用：") +
          (x.estimated ? bytes(x.estimated) : "—") +
          (x.estimated + x.reserve > x.free
            ? t(" ⚠ May reach reserve", " ⚠ 可能触及预留空间")
            : "") +
          t(". Optional terminal dry run:", "。也可在终端预检："),
        x.command,
      );
      showConfirm("recover", x.nonce, x.targets.length);
    },
  );
$("merge").onclick = () =>
  run(
    t("Comparing both sequences without copying…", "正在比较，不执行复制…"),
    async () => {
      result();
      let x = await api("merge", {
          id: active.report_id,
          source: $("source").value,
        }),
        r = x.result;
      result(
        t("Dry run · would copy: ", "预检 · 可复制：") +
          (nums(r.would_copy) || "0") +
          t(" · identical: ", " · 相同：") +
          (r.identical || []).length +
          t(" · conflicts: ", " · 冲突：") +
          (nums(r.conflicts) || "0") +
          t(" · skipped: ", " · 跳过：") +
          (r.skipped || []).length +
          t(". Optional terminal dry run:", "。亦可在终端预检："),
        x.command,
      );
      showConfirm("merge", x.nonce, r.would_copy.length);
    },
  );
function saveJob(id) {
  try {
    if (id) sessionStorage.setItem("rr-job-id", id);
    else sessionStorage.removeItem("rr-job-id");
  } catch {}
}
function paintJob(j) {
  $("jobBox").hidden = false;
  $("jobTitle").textContent =
    (j.kind === "transfer"
      ? t("Drive transfer", "换盘复制")
      : j.kind === "assemble"
        ? t("Assembly", "组装序列")
        : j.kind === "recover"
          ? t("Blender recovery", "Blender 补渲")
          : t("Frame merge", "帧合并")) +
    " · " +
    j.done +
    "/" +
    j.total;
  $("jobProgress").max = Math.max(1, j.total);
  $("jobProgress").value = j.done;
  $("stopJob").hidden = j.state !== "running";
  $("useFolder").hidden = true;
  let s = j.message || "";
  if (j.timing && j.state === "running")
    s += t(" · ETA ", " · 预计剩余 ") + eta(j.timing.remaining_seconds);
  if (j.outcome) {
    let o = j.outcome;
    if (j.kind === "transfer") {
      s =
        t("Copied ", "已复制 ") +
        o.copied.length +
        t(" · matched ", " · 已核对 ") +
        o.kept.length +
        t(" · remaining holes: ", " · 新盘待补：") +
        (nums(o.holes) || "—") +
        "\n" +
        o.folder;
      offerFolder(o.folder, false, true);
    } else if (j.kind === "assemble") {
      s = t("Verified copy: ", "已验证副本：") + o.folder;
      offerFolder(o.folder, false);
    } else if (j.kind === "recover") {
      s =
        t("New frames: ", "新增帧：") +
        (nums(o.installed) || "0") +
        t(" · preserved: ", " · 保留：") +
        (o.preserved || []).length;
      let alts = Object.entries(o.alternates || {});
      if (alts.length)
        s +=
          t(
            "\nOriginal damaged files are unchanged. Valid replacements:\n",
            "\n原有坏帧未替换；已验证的替代文件：\n",
          ) +
          alts.map(([n, path]) => "#" + n + " → " + path).join("\n") +
          t(
            "\nRescan and select Assemble sequence to combine verified copies.",
            "\n重新扫描并选择「组装完整序列」，即可生成独立副本。",
          );
      if (o.job_dir) s += "\n" + o.job_dir;
      if (alts.length)
        offerFolder(alts[0][1].replace(/[\\/][^\\/]+$/, ""), true);
    } else
      s =
        t("Copied: ", "已复制：") +
        (nums(o.copied) || "0") +
        t(" · conflicts skipped: ", " · 保留冲突：") +
        (nums(o.conflicts) || "0") +
        t(" · unchanged / skipped: ", " · 相同或跳过：") +
        ((o.identical || []).length + (o.skipped || []).length);
  }
  $("jobDetail").textContent = s;
}
async function poll(id) {
  if (ongoing !== id) return;
  try {
    let j = await api("status", { job_id: id });
    paintJob(j);
    if (j.state === "running") {
      setTimeout(() => poll(id), 900);
      return;
    }
    ongoing = null;
    saveJob(null);
    invalidate();
    lock(false);
    notify(
      j.state === "complete"
        ? t(
            "Job complete. Rescan to refresh the frame map.",
            "操作完成。请重新扫描以更新逐帧状态。",
          )
        : j.message,
      j.state === "complete" ? "" : "error",
    );
  } catch (e) {
    if (ongoing !== id) return;
    if (e.status === 400 || e.status === 403) {
      ongoing = null;
      saveJob(null);
      lock(false);
      notify(e.message, "error");
      return;
    }
    notify(
      t("Status unavailable; retrying. ", "暂无法获取状态，正在重试。") +
        e.message,
      "pending",
    );
    setTimeout(() => poll(id), 2500);
  }
}
$("apply").onclick = () => {
  if (!pending || !$("ackPlan").checked || !active) return;
  let prev = pending;
  $("apply").disabled = true;
  run(
    t("Submitting the reviewed local job…", "正在提交已核对的本地操作…"),
    async () => {
      let x = await api("apply", {
        id: active.report_id,
        nonce: prev.nonce,
        confirmed: true,
      });
      stopWatch();
      ongoing = x.job_id;
      $("stopJob").hidden = false;
      $("jobDetail").textContent = "";
      $("jobProgress").value = 0;
      $("useFolder").hidden = true;
      saveJob(ongoing);
      result();
      $("jobBox").hidden = false;
      $("jobTitle").textContent = t("Starting…", "正在启动…");
      poll(ongoing);
    },
  );
};
$("stopJob").onclick = async () => {
  if (!ongoing) return;
  try {
    await api("stop", { job_id: ongoing });
    notify(
      t(
        "Stop requested. Pending frames are unverified.",
        "已请求停止，未提交的帧需要重新验证。",
      ),
      "pending",
    );
  } catch (e) {
    notify(e.message, "error");
  }
};
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(lastCmd);
    notify(t("Copied command.", "命令已复制。"));
  } catch {
    notify(
      t("Select and copy the command above.", "请手动选中并复制命令。"),
      "pending",
    );
  }
};
$("htmlReport").onclick = () =>
  run(t("Building local report…", "生成离线快照…"), async () => {
    const r = await api("report", {
      id: active.report_id,
      lang,
      thumbnails: $("embed").checked,
    });
    const a = document.createElement("a"),
      u = URL.createObjectURL(
        new Blob([r.html], { type: "text/html;charset=utf-8" }),
      );
    a.href = u;
    a.download = "RenderRescue-report.html";
    a.click();
    setTimeout(() => URL.revokeObjectURL(u), 10000);
  });
$("json").onclick = () => {
  if (!active) return;
  let b = new Blob([JSON.stringify(active.report, null, 2)], {
      type: "application/json",
    }),
    a = document.createElement("a"),
    u = URL.createObjectURL(b);
  a.href = u;
  a.download = "renderrescue-scan.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1500);
};
$("folder").addEventListener("input", () => {
  if (demoActive || imported) {
    imported = false;
    demoActive = false;
    for (const k of fields.slice(1)) $(k).value = $(k).defaultValue;
  }
  $("patterns").hidden = $("observed").hidden = true;
  resetPaths();
  fileExample();
});
function resetPaths() {
  clearScene();
  for (const key of ["trusted", "scene", "drive", "parent", "alternate"])
    $(key).value = "";
  $("skip").checked = $("hold").checked = false;
  $("fps").value = $("fps").defaultValue;
  $("jobBox").hidden = true;
  $("source").value = "";
  $("project").value = "";
  $("output").value = "";
}
$("doctor").onclick = () =>
  run(t("Checking tools…", "正在检测本机环境…"), async () => {
    const bar = $("health");
    if (!bar.hidden) {
      bar.hidden = true;
      return;
    }
    const info = await api("doctor", {});
    bar.hidden = false;
    const tool = (k) =>
      k + " " + (info[k.toLowerCase()] ? "✓" : t("not found", "未找到"));
    bar.textContent =
      [
        info.os + " " + info.machine,
        "Python " + info.python,
        "Pillow " + info.pillow,
        tool("Blender"),
        tool("FFmpeg"),
        tool("FFprobe"),
      ].join(" · ") +
      t(
        " · Discovery only. Check your device in Resume render.",
        " · 仅检查程序是否可发现。设备可用性请在断点续渲中预检。",
      );
  });
$("detect").onclick = () =>
  run(t("Finding patterns…", "正在识别模板…"), async () => {
    const { groups } = await api("detect", { folder: $("folder").value });
    if (!groups.length)
      throw Error(
        t(
          "No filenames ending in frame digits found.",
          "未找到以帧编号结尾的图像文件。",
        ),
      );
    const list = $("patterns");
    list.replaceChildren(
      ...groups.map(
        (g) =>
          new Option(
            g.pattern + " · " + g.first + "–" + g.last + " (" + g.count + ")",
            g.pattern,
          ),
      ),
    );
    list.hidden = $("observed").hidden = false;
    list.onchange = () => {
      $("pattern").value = list.value;
      fileExample();
      invalidate();
    };
    list.onchange();
  });
$("issue").onclick = () => {
  const fs = active.report.frames;
  for (let k = 1; k <= fs.length; k++) {
    const idx = (selected + k) % fs.length;
    if (fs[idx].status !== "valid") {
      select(idx);
      break;
    }
  }
};
function updateGuide(r) {
  const c = r.counts,
    percent = (100 * c.valid) / r.frames.length;
  $("coverage").value = percent;
  $("coverage").setAttribute(
    "aria-label",
    status("valid") + " " + percent.toFixed(1) + "%",
  );
  $("issue").disabled = c.valid === r.frames.length;
  $("mapMeta").textContent =
    percent.toFixed(1) + "% · " + $("mapMeta").textContent;
  $("advice").textContent =
    c.missing === r.frames.length
      ? t(
          "No filenames matched. Check the folder, pattern and range before planning a full render.",
          "没有匹配的文件。请核对目录、模板和帧段，以免误补整段动画。",
        )
      : c.busy || c.unverified || c.mismatch
        ? t("Review held frames before rendering.", "请先核对暂缓处理的帧。")
        : r.repair_frames.length
          ? t(
              "Stop other renderers. Check a second folder before rendering missing frames.",
              "先停止其他渲染进程。如果有其他设备的帧，请先合并，再补渲。",
            )
          : t(
              "All frames decoded. Export a preview below.",
              "全部帧已解码，可在下方导出预览。",
            );
  if (r.cached_frames)
    $("advice").textContent +=
      " · " + t("Cached: ", "监控缓存：") + r.cached_frames;
  updateDuration();
}
function updateDuration() {
  if (!active) {
    $("duration").textContent = "";
    return;
  }
  const r = active.report,
    fps = Number($("fps").value);
  let n = r.frames.findIndex((f) => f.status !== "valid");
  if (n < 0 || ($("hold").checked && n > 0)) n = r.frames.length;
  if ($("skip").checked) n = r.counts.valid;
  $("duration").textContent =
    n && fps > 0 && fps <= 240
      ? n + t(" output frames · ", " 帧 · ") + (n / fps).toFixed(2) + " s"
      : t(
          "Check the first frame, gap mode and FPS.",
          "请核对首帧、断帧处理模式及帧率。",
        );
}
for (const k of ["hold", "skip", "fps"])
  $(k).oninput = () => {
    if (k !== "fps" && $(k).checked)
      $(k === "hold" ? "skip" : "hold").checked = false;
    updateDuration();
  };
$("assemble").onclick = () =>
  run(t("Verifying sources…", "正在验证原帧与替代帧…"), async () => {
    result();
    const x = await api("assemble", {
      id: active.report_id,
      alternate: $("alternate").value,
      parent: $("parent").value,
      reserve_mib: $("copyReserve").value,
    });
    result(
      x.count +
        t(" files · ", " 个文件 · ") +
        bytes(x.total_bytes) +
        t(" · Alternates: ", " · 替代帧：") +
        (nums(x.alternate_frames) || "—"),
    );
    showConfirm("assemble", x.nonce, x.count);
  });
$("verify").onclick = () =>
  run(
    t(
      "Reading all files listed in verified.json…",
      "核对 verified.json 中的全部帧…",
    ),
    async () => {
      $("verified").textContent = "";
      const v = await api("verify", { id: active.report_id });
      const bad = Object.keys(v.problems);
      $("verified").textContent =
        v.matched +
        "/" +
        v.total +
        t(" files match the receipt", " 个文件与组装记录一致") +
        (bad.length
          ? t(" · Check: ", " · 请核对：") + bad.slice(0, 10).join(", ")
          : "");
      $("verified").classList.toggle("failed", bad.length > 0);
    },
  );
function scanDestination(folder) {
  $("folder").value = folder;
  $("patterns").hidden =
    $("observed").hidden =
    $("continueDrive").hidden =
      true;
  $("output").value = $("source").value = $("alternate").value = "";
  $("reserve").value = $("diskFloor").value;
  $("tabPlan").click();
  $("scanform").requestSubmit();
}
for (const id of [...fields, "drive", "diskFloor"])
  $(id).addEventListener("input", () => {
    $("continueDrive").hidden = true;
  });
$("transfer").onclick = () =>
  run(t("Comparing source and destination…", "正在核对两个目录…"), async () => {
    result();
    $("continueDrive").hidden = true;
    const x = await api("transfer", {
      id: active.report_id,
      target: $("drive").value,
      reserve_mib: $("diskFloor").value,
    });
    const lines = [
      x.target,
      t("Copy: ", "待复制：") +
        (nums(x.copy) || "—") +
        t(" · already identical: ", " · 已核对一致：") +
        x.kept.length,
      t("Remaining holes: ", "换盘后待补：") + (nums(x.holes) || "—"),
      t("Copy / estimated render / free: ", "复制 / 预计补渲 / 可用：") +
        [x.copy_bytes, x.estimated_render_bytes, x.free_bytes]
          .map(bytes)
          .join(" / "),
    ];
    if (x.same_volume)
      lines.push(
        t(
          "Same volume. This will consume more space on the current drive.",
          "同一卷。复制会继续占用当前盘的空间。",
        ),
      );
    if (x.free_bytes < x.copy_bytes + x.estimated_render_bytes + x.reserve)
      lines.push(
        t(
          "The remaining renders may exceed available space.",
          "复制后空间可能不够补渲，请考虑更大的磁盘。",
        ),
      );
    result(lines.join("\n"));
    if (x.copy.length) showConfirm("transfer", x.nonce, x.copy.length);
    else {
      $("continueDrive").hidden = false;
      $("continueDrive").onclick = () => scanDestination(x.target);
    }
  });
function offerFolder(folder, isAlt, drive = false) {
  const btn = $("useFolder");
  btn.hidden = false;
  btn.textContent = drive
    ? t("Scan destination & plan", "扫描新目录并准备续渲")
    : isAlt
      ? t("Rescan & assemble", "重扫并组装序列")
      : t("Scan verified copy", "扫描完整副本");
  btn.onclick = () => {
    if (drive) return scanDestination(folder);
    if (isAlt) $("alternate").value = folder;
    else {
      $("folder").value = folder;
      $("patterns").hidden = $("observed").hidden = true;
      $("output").value = "";
      $("skip").checked = $("hold").checked = false;
    }
    $(isAlt ? "tabBuild" : "tabPreview").click();
    $("scanform").requestSubmit();
  };
}
let sceneMeta = null,
  imported = false;
function clearScene() {
  sceneMeta = null;
  $("sceneInfo").hidden = $("useScene").hidden = true;
}
function sceneSummary() {
  if (!sceneMeta) return;
  const m = sceneMeta;
  const ok =
    m.frame_step === 1 &&
    m.fps >= 0.01 &&
    m.fps <= 240 &&
    m.frame_end - m.frame_start < 50000;
  $("sceneInfo").hidden = false;
  $("sceneInfo").textContent =
    [
      m.scene,
      m.frame_start + "–" + m.frame_end,
      m.width + " × " + m.height,
      Number(m.fps.toFixed(4)) + " fps",
      m.file_format,
    ].join(" · ") +
    (!ok
      ? t(
          " — Enter a continuous range of up to 50,000 frames manually. Check frame step and FPS.",
          " — 请手动选择不超过 5 万帧的连续区间，核对帧步长和帧率。",
        )
      : "") +
    (!m.supported
      ? t(" · Scan only. Recovery unavailable. ", " · 仅扫描，无法补渲。") +
        m.limitations.join(" · ")
      : "");
  $("useScene").hidden = !ok;
}
$("trusted").addEventListener("input", () => {
  if ($("trusted").value !== $("project").value) $("scene").value = "";
});
for (const k of ["trusted", "scene", "blender", "project"])
  $(k).addEventListener("input", clearScene);
$("readScene").onclick = () =>
  run(t("Reading saved scene…", "正在读取已保存的场景…"), async () => {
    clearScene();
    if (!$("trusted").value.trim())
      throw Error(
        t("Choose a trusted .blend first.", "请先选择可信的 .blend 工程。"),
      );
    sceneMeta = await api("settings", {
      project: $("trusted").value,
      blender: $("blender").value,
      scene: $("scene").value,
    });
    sceneSummary();
  });
$("useScene").onclick = () => {
  if (!sceneMeta || busy || ongoing || $("useScene").hidden) return;
  const m = sceneMeta;
  imported = true;
  for (const [k, v] of Object.entries({
    start: m.frame_start,
    end: m.frame_end,
    width: m.width,
    height: m.height,
    fps: m.fps,
    project: $("trusted").value,
    scene: m.scene,
  }))
    $(k).value = v;
  $("advanced").open = true;
  fileExample();
  clearScene();
  notify(
    t(
      "Settings filled. Check the filename pattern and scan.",
      "已填入工程设置。请核对文件名模板，再扫描。",
    ),
    "pending",
  );
  $("pattern").focus();
};
function fileExample() {
  const pattern = $("pattern").value,
    first = $("start").value,
    last = $("end").value;
  const name = (n) =>
    pattern.replace(
      /#+/,
      (h) => (n < 0 ? "-" : "") + String(Math.abs(n)).padStart(h.length, "0"),
    );
  $("fileExample").textContent =
    first && last && pattern.length <= 255 && pattern.match(/#+/g)?.length === 1
      ? name(first) + " → " + name(last)
      : "";
}
for (const k of ["pattern", "start", "end"])
  $(k).addEventListener("input", fileExample);
translate();

try {
  let id = sessionStorage.getItem("rr-job-id");
  if (id && token)
    api("status", { job_id: id })
      .then((j) => {
        if (j.state === "running") {
          ongoing = id;
          lock(false);
          poll(id);
        } else {
          paintJob(j);
          saveJob(null);
        }
      })
      .catch(() => saveJob(null));
} catch {}

window.addEventListener("pagehide", stopWatch);

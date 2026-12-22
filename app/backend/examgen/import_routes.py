"""/api/import: turn a teacher's own documents into questions, a lab, an échéancier or a plan de cours (doc_import.py).

The local AI route needs the Ollama server of Paramètres › Correction assistée; the prompt route always works."""
from __future__ import annotations

import contextvars
import json
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from . import correction as CR, doc_import as DI, ics_import as II, import_tikz as TZ, labs as LB, latex as LX
from . import moodle_import as MI, plan_cours as PC, planner as PL
from .generate import preview_question
from .library import Library
from .model import Question
from .values import DrawError

router = APIRouter(prefix="/api/import")
MAX_FILE = 25 * 1024 * 1024
MAX_COMPILED = 60   # questions compiled for the preview of one import


def _api():
    from . import api   # late: api includes this router
    return api


def _ai() -> dict[str, Any] | None:
    """The Ollama settings when a local AI is set, else None."""
    from . import latex as LX
    try:
        s = CR.settings(_api().lib().config, restricted=LX.RESTRICTED)
    except CR.CorrectionError:
        return None
    return s if s["enabled"] else None


def _err(exc: Exception) -> HTTPException:
    return HTTPException(422, str(exc))


# ------------------------------------------------------------------ long imports in the background
# A conversion by the AI, or the preview of many questions, can take minutes: longer than a proxy in front of the
# app waits for an answer (504). With `background`, the route answers at once with a job that the page asks about.
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()
_JOB_TTL = 3600


def _start(work: Any) -> dict[str, str]:
    """Run `work()` in a thread, in this request's context (the teacher, their bank); its result is kept an hour."""
    jid = uuid.uuid4().hex
    job: dict[str, Any] = {"user": _api()._user_key(), "status": "running", "t": time.time()}
    with _JOBS_LOCK:
        for k in [k for k, j in _JOBS.items() if time.time() - j["t"] > _JOB_TTL]:
            del _JOBS[k]
        _JOBS[jid] = job
    ctx = contextvars.copy_context()

    def run() -> None:
        try:
            job["result"] = ctx.run(work)
            job["status"] = "done"
        except HTTPException as exc:
            job.update(status="error", code=exc.status_code, error=exc.detail)
        except Exception as exc:  # noqa: BLE001 - the page shows the error instead of waiting forever
            job.update(status="error", code=500, error=str(exc) or exc.__class__.__name__)
        job["t"] = time.time()

    threading.Thread(target=run, daemon=True, name=f"import-{jid}").start()
    return {"job": jid}


@router.get("/jobs/{jid}")
def job_status(jid: str) -> dict[str, Any]:
    """running, done (with the result) or error (with the message and its HTTP code)."""
    job = _JOBS.get(jid)
    if job is None or job["user"] != _api()._user_key():
        raise HTTPException(404, "Importation introuvable (l'application a peut-être redémarré) : relancez-la.")
    if job["status"] == "running":
        return {"status": "running", "elapsed": round(time.time() - job["t"])}
    return {k: v for k, v in job.items() if k not in ("user", "t")}


async def _run(background: Any, work: Any) -> Any:
    """`work()` now (in a worker thread), or as a background job when the page asks for one."""
    if str(background or "").lower() in {"1", "true"}:
        return _start(work)
    return await run_in_threadpool(work)


def _topics(course: str) -> list[str]:
    return _api().lib().topics(course) if course else []


@router.get("/info")
def info() -> dict[str, Any]:
    s = _ai()
    return {"kinds": DI.KINDS, "extensions": sorted(DI.EXTENSIONS), "local_ai": bool(s),
            "model": (s or {}).get("text_model", "")}


@router.post("/prompt")
def prompt(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """The prompt to copy into any AI, with the document attached there (or its text, when given)."""
    try:
        kind, course = str(payload.get("kind") or ""), str(payload.get("course") or "")
        text = payload.get("text")
        names = [str(n) for n in payload.get("names") or [] if n] if isinstance(payload.get("names"), list) else None
        return {"prompt": DI.build_prompt(kind, course=course, topics=_topics(course),
                                          text=str(text) if text else None, tikz=_var_opts(payload)["tikz"],
                                          names=names)}
    except DI.ImportError_ as exc:
        raise _err(exc) from exc


async def _read(file: UploadFile) -> tuple[str, bytes]:
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "Fichier trop gros (25 Mo au plus)")
    return file.filename or "document", data


async def _read_all(files: list[Any]) -> list[tuple[str, bytes]]:
    """The documents of one import (one `file` field each), at most DI.MAX_DOCS."""
    if len(files) > DI.MAX_DOCS:
        raise HTTPException(422, f"Trop de documents : {DI.MAX_DOCS} au plus à la fois.")
    return [await _read(f) for f in files]


@router.post("/extract")
async def extract(file: list[UploadFile] = File(...)) -> dict[str, Any]:
    """The text and images of the document, or of several documents as one (their images numbered one after the
    other, in the order given)."""
    docs = await _read_all(file)
    try:
        ex = await run_in_threadpool(DI.extract_many, docs)
    except DI.ImportError_ as exc:
        raise _err(exc) from exc
    return {"name": ", ".join(n for n, _ in docs), "text": ex.text, "chars": len(ex.text), "images": len(ex.images),
            "skipped": ex.skipped}


@router.post("/local")
async def local(kind: str = Form(...), course: str = Form(""), text: str = Form(""), auto_variables: str = Form("true"),
                tikz: str = Form("true"), background: str = Form(""),
                file: list[UploadFile] | None = File(None)) -> dict[str, Any]:
    """Convert with the local AI: the document (or pasted text) goes to the Ollama server, the YAML comes back.
    The images go with the prompt, so that a model that reads images draws the figures in TikZ in the same answer.
    Several documents of questions are converted one after the other (a shorter prompt each), in one answer."""
    s = _ai()
    if not s:
        raise HTTPException(409, "Aucune IA locale : entrez l'adresse du serveur Ollama dans Paramètres, "
                                 "ou utilisez « Avec une autre IA ».")
    images = None
    try:
        opts = _var_opts({"auto_variables": auto_variables, "tikz": tikz})
        parts: list[DI.Extracted] = [DI.Extracted(text)]
        if file:
            docs = await _read_all(file)
            parts = await run_in_threadpool(DI.extract_each, docs)
            images = [im for ex in parts for im in ex.images]
            if kind != "questions" and len(parts) > 1:   # a lab or a plan in several files: one answer from all
                parts = [await run_in_threadpool(DI.extract_many, docs)]
        parts = [ex for ex in parts if ex.text.strip()]
        if not parts:
            raise DI.ImportError_("Le document est vide.")
        topics = _topics(course)
        # a local model writes the questions first, then each solutionnaire on its own (`_improve`): shorter answers,
        # that are not cut by its context
        prompts = [(DI.build_prompt(kind, course=course, topics=topics, text=ex.text, tikz=opts["tikz"],
                                    solutions=False),
                    _shown(ex.images) if kind == "questions" and opts["tikz"] else []) for ex in parts]
    except (DI.ImportError_, ValueError) as exc:
        raise _err(exc) from exc
    ctx = _context()

    def work() -> dict[str, Any]:
        try:
            replies = [_convert(s, prompt, shown) for prompt, shown in prompts]
            replies = [_readable(s, r) for r in replies]
            reply = DI.merge_replies(replies)
            if kind == "questions" and opts["tikz"] and images:
                reply = _draw(s, reply, images)
            reply, result = _improve(s, kind, course, reply, images, ctx, opts, topics)
            return {"reply": reply, **result}
        except (DI.ImportError_, CR.OllamaError, PL.PlanError, LB.LabError, PC.CourseInfoError, ValueError) as exc:
            raise _err(exc) from exc

    return await _run(background, work)


MAX_SHOWN = 6   # images sent with the conversion prompt (each takes room in the model's context)


def _shown(images: list[DI.DocImage] | None) -> list[DI.DocImage]:
    return [im for im in images or [] if not im.name.endswith(".pdf")][:MAX_SHOWN]


def _convert(s: dict[str, Any], prompt: str, shown: list[DI.DocImage]) -> str:
    """The local AI's answer; with the document's images when there are some, without them if the model cannot read
    images (the vision model then redraws them, `_draw`)."""
    ai = CR.Ollama(s["url"], s.get("timeout_s", 600))
    if shown:
        nums = ", ".join(f"[Image {im.n}]" for im in shown)
        try:
            return str(ai.chat(s["text_model"], prompt + f"\n\nImages jointes, dans l'ordre : {nums}. "
                               "Redessine-les en TikZ dans les questions qui les utilisent.",
                               images=[im.data for im in shown], num_ctx=32768))
        except CR.OllamaError as exc:
            if "injoignable" in str(exc):
                raise
    return str(ai.chat(s["text_model"], prompt, num_ctx=32768))


@router.post("/fix")
async def fix(request: Request) -> dict[str, Any]:
    """Ask the local AI to correct the questions that did not compile or are incomplete, one by one; the corrected
    answer is read again (a correction that makes a question worse is dropped)."""
    s = _ai()
    if not s:
        raise HTTPException(409, "Aucune IA locale : copiez plutôt la demande de correction dans votre IA.")
    payload, images = await _payload(request)
    kind, course = str(payload.get("kind") or ""), str(payload.get("course") or "")
    reply = str(payload.get("reply") or "")
    failures = _failures(payload)
    if not reply.strip():
        raise _err(DI.ImportError_("Aucune réponse à corriger."))
    only = {int(f["index"]) for f in failures if str(f.get("index") or "").isdigit()} or None
    ctx = _context()
    topics = _topics(course)
    opts = {**_var_opts(payload), "edits": None}   # a new answer: the earlier edits may not fit it

    def work() -> dict[str, Any]:
        try:
            fixed, result = _improve(s, kind, course, _readable(s, reply), images, ctx, opts, topics,
                                     only=only, rounds=1)
            return {"reply": fixed, **result}
        except (DI.ImportError_, CR.OllamaError, ValueError) as exc:
            raise _err(exc) from exc

    return await _run(payload.get("background"), work)


MAX_FIX_ROUNDS = 2   # times a question goes back to the local AI after the conversion
MAX_FIXED = 40       # questions sent back in one round


def _reasons(d: dict[str, Any]) -> list[str]:
    """What the AI must correct in a draft: its compile error, then the checks of import_check."""
    out = [str(x) for x in d.get("issues") or []]
    if d.get("compile_error"):
        line = "Ne compile pas avec pdflatex : " + str(d["compile_error"])
        if d.get("near"):
            line += f" (près de : {d['near']})"
        if d.get("hint"):
            line += f". {d['hint']}"
        out.insert(0, line)
    elif d.get("error") and not out:
        out.append(f"La question ne se lit pas : {d['error']}.")
    return out


def _score(d: dict[str, Any]) -> int:
    """How bad a draft is: unreadable, then not compiling, then each thing to correct."""
    return (1000 if d.get("error") else 0) + (100 if d.get("compile_error") else 0) + len(d.get("issues") or [])


def _readable(s: dict[str, Any], reply: str) -> str:
    """The answer, or the AI's own correction of it when its YAML cannot be read at all (once)."""
    try:
        DI.parse_reply(reply)
        return reply
    except DI.ImportError_ as exc:
        why = str(exc)
    if not reply.strip():
        return reply
    prompt = (DI._COMMON + "\n\nCe YAML ne se lit pas (" + why + "). Corrige seulement la syntaxe YAML (indentation, "
              "textes LaTeX en bloc « | », pas de guillemets doubles autour d'un texte qui contient \\) et renvoie-le "
              "complet, sans rien changer d'autre.\n\n```yaml\n" + DI._yaml_of(reply) + "\n```")
    try:
        fixed = str(CR.Ollama(s["url"], s.get("timeout_s", 600)).chat(s["text_model"], prompt, num_ctx=32768))
        DI.parse_reply(fixed)
        return fixed
    except (CR.OllamaError, DI.ImportError_):
        return reply


def _improve(s: dict[str, Any], kind: str, course: str, reply: str, images: list[DI.DocImage] | None,
             ctx: dict[str, Any], opts: dict[str, Any], topics: list[str], *, only: set[int] | None = None,
             rounds: int | None = None) -> tuple[str, dict[str, Any]]:
    """The answer read and compiled; then each question that does not compile, cannot be read or is incomplete
    (no solutionnaire, an equation that fails, a range where an answer is impossible…) goes back to the local AI on
    its own with what to correct, and the whole is read again; at most `rounds` times. A correction that leaves a
    question worse than before is dropped. Returns the final answer and its preview, with `auto_fix` (what was done)."""
    result = _preview(kind, course, reply, "", "", images, ctx, True, opts)
    if kind != "questions":
        return reply, result
    ai = CR.Ollama(s["url"], s.get("timeout_s", 600))
    rounds = MAX_FIX_ROUNDS if rounds is None else rounds
    sent: set[int] = set()
    done = 0
    for _ in range(rounds):
        todo = [d for d in result["questions"] if _reasons(d) and (only is None or d["index"] in only)][:MAX_FIXED]
        if not todo:
            break
        data = DI.parse_reply(reply)
        qs = data["questions"]
        before: dict[int, tuple[Any, int]] = {}
        for d in todo:
            i = d["index"]
            item = qs[i - 1]
            source = item["_unreadable"] if isinstance(item, dict) and "_unreadable" in item else item
            if not isinstance(source, (dict, str)):
                continue
            prompt = DI.build_question_fix_prompt(source, _reasons(d), course=course, topics=topics, tikz=opts["tikz"])
            try:
                answer = str(ai.chat(s["text_model"], prompt, num_ctx=32768))
            except CR.OllamaError as exc:
                if "injoignable" in str(exc):
                    raise
                continue
            new = DI.parse_question(answer)
            sent.add(i)
            if new is not None:
                before[i] = (item, _score(d))
                qs[i - 1] = new
        if not before:
            break
        new_reply = DI.dump_reply(data)
        new_result = _preview(kind, course, new_reply, "", "", images, ctx, True, opts)
        worse = [i for i, (_, sc) in before.items() if _score(new_result["questions"][i - 1]) > sc]
        if worse:   # the earlier version of those questions was better
            for i in worse:
                qs[i - 1] = before[i][0]
            new_reply = DI.dump_reply(data)
            new_result = _preview(kind, course, new_reply, "", "", images, ctx, True, opts)
        done += len(before) - len(worse)
        reply, result = new_reply, new_result
    left = sum(1 for d in result["questions"] if _reasons(d))
    result["auto_fix"] = {"sent": len(sent), "improved": done, "left": left}
    return reply, result


@router.post("/fix-prompt")
def fix_prompt(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """The same correction request, to copy into any AI."""
    try:
        return {"prompt": DI.build_fix_prompt(str(payload.get("reply") or ""), _failures(payload))}
    except DI.ImportError_ as exc:
        raise _err(exc) from exc


def _failures(payload: dict[str, Any]) -> list[dict[str, str]]:
    raw = payload.get("failures") or []
    if isinstance(raw, str):
        raw = json.loads(raw or "[]")
    out = []
    for f in raw:
        if isinstance(f, dict):
            d: dict[str, Any] = {k: str(f.get(k) or "") for k in ("title", "error", "hint", "near", "index")}
            d["issues"] = [str(x) for x in f.get("issues") or [] if x] if isinstance(f.get("issues"), list) else []
            out.append(d)
    return out


async def _payload(request: Request) -> tuple[dict[str, Any], list[DI.DocImage] | None]:
    """The fields of a JSON body, or of a form with the document (whose images the questions use)."""
    if not request.headers.get("content-type", "").startswith("multipart/"):
        body = await request.json()
        return body, await run_in_threadpool(_moodle_images, body)
    form = await request.form()
    payload: dict[str, Any] = {k: v for k, v in form.items() if isinstance(v, str)}
    for k in ("keep", "failures", "variables"):
        if payload.get(k):
            try:
                payload[k] = json.loads(payload[k])
            except ValueError:
                raise HTTPException(422, f"Champ {k} illisible") from None
    files = [f for f in form.getlist("file") if not isinstance(f, str)]
    if not files:
        return payload, await run_in_threadpool(_moodle_images, payload)
    docs = await _read_all(files)
    try:
        ex = await run_in_threadpool(DI.extract_many, docs)
    except DI.ImportError_ as exc:
        raise _err(exc) from exc
    return payload, ex.images


# ------------------------------------------------------------------ a Moodle question bank (moodle_import.py), no AI
MAX_MOODLE_FILE = 600 * 1024 * 1024   # a course backup, its documents included
MAX_MOODLE_BATCH = 200                # questions converted, compiled and reviewed at once
_MOODLE_TTL = 24 * 3600


def _moodle_base() -> Path:
    api = _api()
    return api._PREVIEWS / api._user_key() / "moodle"


def _moodle(token: Any) -> MI.Import:
    if not re.fullmatch(r"[0-9a-f]{32}", str(token or "")):
        raise _err(DI.ImportError_("Choisissez d'abord le fichier de Moodle."))
    return MI.Import(_moodle_base() / str(token))


def _moodle_images(payload: Any) -> list[DI.DocImage] | None:
    """The images of the Moodle file the questions come from (None: the questions come from a document)."""
    if not isinstance(payload, dict) or not payload.get("moodle"):
        return None
    try:
        return _moodle(payload["moodle"]).images(str(payload.get("reply") or ""))
    except DI.ImportError_ as exc:
        raise _err(exc) from exc


@router.post("/moodle")
async def moodle_read(course: str = Form(""), background: str = Form(""), file: UploadFile = File(...)) -> dict[str, Any]:
    """Read a Moodle file (« Format XML Moodle », or a .mbz backup): its categories, each with a proposed theme."""
    if (file.size or 0) > MAX_MOODLE_FILE:
        raise HTTPException(413, "Fichier trop gros (600 Mo au plus) : exportez plutôt la banque en « Format XML Moodle ».")
    base, token, name = _moodle_base(), uuid.uuid4().hex, file.filename or ""
    base.mkdir(parents=True, exist_ok=True)
    topics = _topics(course)
    copy = base / f"{token}.upload"       # the upload is closed when the request ends, before a background job
    try:
        with copy.open("wb") as out:
            await run_in_threadpool(shutil.copyfileobj, file.file, out)
    except OSError:
        copy.unlink(missing_ok=True)
        raise

    def work() -> dict[str, Any]:
        try:
            for old in base.iterdir():    # the files of earlier imports
                if time.time() - old.stat().st_mtime > _MOODLE_TTL:
                    shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)
            with copy.open("rb") as f:
                out = MI.Import.create(base / token, name, f).summary()
        except DI.ImportError_ as exc:
            shutil.rmtree(base / token, ignore_errors=True)
            raise _err(exc) from exc
        finally:
            copy.unlink(missing_ok=True)
        for c in out["categories"]:
            c["topic"] = MI.default_topic(c["path"], topics, DI.slug)
        return {"token": token, **out}

    return await _run(background, work)


@router.post("/moodle/questions")
async def moodle_questions(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """The questions of the chosen categories (`topics`: category -> theme), as the YAML and its preview."""
    imp, course = _moodle(payload.get("moodle")), str(payload.get("course") or "")
    raw = payload.get("topics")
    topics = {str(k): DI.slug(v, "Importees") for k, v in raw.items()} if isinstance(raw, dict) else {}
    ctx, opts = _context(), _var_opts({**payload, "auto_variables": False, "tikz": False})

    def work() -> dict[str, Any]:
        try:
            items = imp.questions(topics)
            if not items:
                raise DI.ImportError_("Choisissez au moins une catégorie.")
            if len(items) > MAX_MOODLE_BATCH:
                raise DI.ImportError_(f"{len(items)} questions choisies : {MAX_MOODLE_BATCH} au plus à la fois. "
                                      "Importez quelques catégories, puis les autres.")
            reply = DI.dump_reply({"questions": items})
            return {"reply": reply, **_preview("questions", course, reply, images=imp.images(reply), ctx=ctx, opts=opts)}
        except (DI.ImportError_, ValueError) as exc:
            raise _err(exc) from exc

    return await _run(payload.get("background"), work)


def _mark_duplicates(L: Library, course: str, drafts: list[dict[str, Any]]) -> None:
    """The questions already in the bank with the same text (a file imported twice)."""
    def key(body: str, choices: Any) -> str:
        return " ".join((body + " " + " ".join(map(str, choices or []))).split())
    have = {key(q.body, q.choices): q.id for q in L.questions(course)}
    for d in drafts:
        if not d.get("error"):
            same = have.get(key(d["payload"]["body"], d["payload"]["meta"].get("choices")))
            if same:
                d["duplicate"] = same


def _context() -> dict[str, Any]:
    """What the preview needs from the request (the teacher's bank and preview folder), read before any thread."""
    api = _api()
    return {"lib": api.lib(), "previews": api._PREVIEWS / api._user_key(), "author": api._author()}


_LINE = re.compile(r"^l\.\d+\s?(.*)$", re.M)


def _compile_drafts(L: Library, drafts: list[dict[str, Any]], images: list[DI.DocImage] | None, base: Path,
                    limit: int = MAX_COMPILED) -> None:
    """Compile each question once, as it will print: a preview PDF, or the error in plain French."""
    by_name = {im.name: im for im in images or []}
    todo = [d for d in drafts if not d.get("error")][:limit]

    def one(d: dict[str, Any]) -> None:
        p = d["payload"]
        try:
            q = Question.from_dict(d["id"], p["meta"], p["body"], solution_tex=p.get("solution_tex") or "")
            pid = uuid.uuid4().hex
            wd = base / pid
            (wd / "Figures").mkdir(parents=True, exist_ok=True)
            for f in q.figures:
                if f in by_name:
                    (wd / "Figures" / f).write_bytes(by_name[f].data)
            preview_question(L, q, seed=1, n=1, workdir=wd)
            d["preview"] = pid
        except LX.LatexError as exc:
            if d.get("with_images") and not d.get("tikz_failed"):   # the drawing may be the culprit: the images
                alt = d.pop("with_images")
                before = (p["body"], p["solution_tex"], list(p["meta"].get("figures") or []), d["tikz"],
                          list(d.get("problems") or []))
                p["body"], p["solution_tex"] = alt["body"], alt["solution_tex"]
                p["meta"]["figures"] = alt["figures"]
                if not alt["figures"]:
                    p["meta"].pop("figures", None)
                d["tikz_failed"], d["tikz"] = True, []
                d["tikz_error"] = re.sub(r"\s*\(question [^)]*\)\s*$", "", str(exc))
                if alt["missing"]:
                    d.setdefault("problems", []).append(f"{', '.join(alt['missing'])} du document introuvable.")
                one(d)
                if d.get("compile_error"):   # not the drawing's fault: the TikZ version and its error
                    p["body"], p["solution_tex"], figs, d["tikz"], d["problems"] = before
                    p["meta"].pop("figures", None)
                    if figs:
                        p["meta"]["figures"] = figs
                    for k in ("tikz_failed", "tikz_error", "compile_error", "hint", "near", "log"):
                        d.pop(k, None)
                else:
                    return
            msg = re.sub(r" ligne \d+", "", str(exc))
            msg = re.sub(r"\s*\(question [^)]*\)\s*$", "", msg)
            d["compile_error"] = msg
            d["hint"] = LX.explain(str(exc), exc.log_excerpt)
            near = _LINE.search(exc.log_excerpt or "")
            if near and near.group(1).strip():
                d["near"] = near.group(1).strip()[:120]
            d["log"] = exc.log_excerpt
        except DrawError as exc:
            d["compile_error"] = f"Valeurs des variables : {exc}"
        except Exception as exc:  # noqa: BLE001 - one bad question must not stop the others
            d["compile_error"] = str(exc) or exc.__class__.__name__

    if todo:
        with ThreadPoolExecutor(max_workers=min(4, len(todo))) as pool:
            list(pool.map(one, todo))


def _draw(s: dict[str, Any], reply: str, images: list[DI.DocImage]) -> str:
    """The local AI's text model cannot see the images: its vision model redraws in TikZ each one the questions use,
    added to the answer (`tikz:`). An image it cannot draw stays an image."""
    try:
        data = DI.parse_reply(reply)
    except DI.ImportError_:
        return reply
    model = s.get("vision_model")
    have = TZ.drawings(data)
    todo = [n for n in TZ.wanted(data) if n not in have][:TZ.MAX_DRAWN]
    by_n = {im.n: im for im in images if not im.name.endswith(".pdf")}
    if not model or not todo:
        return reply
    ai = CR.Ollama(s["url"], s.get("timeout_s", 600))
    drawn: dict[int, str] = {}
    for n in todo:
        if n not in by_n:
            continue
        try:
            code = TZ.clean(ai.chat(model, TZ.PROMPT, images=[by_n[n].data]))
        except CR.OllamaError:
            break   # the server or the model is not there: the images stay
        if code:
            drawn[n] = code
    return TZ.add_to_reply(reply, drawn)


def _flag(v: Any) -> bool:
    return str(v if v is not None else True).lower() not in {"false", "0", "non"}


def _var_opts(payload: dict[str, Any]) -> dict[str, Any]:
    """The options of a questions import: the document's values as variables and figures in TikZ (both on unless
    « false »), the teacher's edits to the variables and the questions that keep the document's images."""
    edits = payload.get("variables")
    if isinstance(edits, str):
        try:
            edits = json.loads(edits or "{}")
        except ValueError:
            raise HTTPException(422, "Champ variables illisible") from None
    keep = payload.get("images_for") or []
    if isinstance(keep, str):
        try:
            keep = json.loads(keep or "[]")
        except ValueError:
            keep = []
    return {"auto_vars": _flag(payload.get("auto_variables")), "tikz": _flag(payload.get("tikz")),
            "check": not payload.get("moodle"),
            "images_for": {int(i) for i in keep if str(i).isdigit()} if isinstance(keep, list) else set(),
            "edits": {str(k): v for k, v in edits.items() if isinstance(v, dict)} if isinstance(edits, dict) else None}


def _preview(kind: str, course: str, reply: str, name: str = "", calendar: str = "",
             images: list[DI.DocImage] | None = None, ctx: dict[str, Any] | None = None,
             compile_: bool = True, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    data = DI.parse_reply(reply)
    ctx = ctx or _context()
    L = ctx["lib"]
    if kind == "questions":
        if not course:
            raise DI.ImportError_("Choisissez le cours qui recevra les questions.")
        drafts = DI.question_drafts(L, course, data, images, **(opts or {}))
        checked = (opts or {}).get("check", True)     # False: questions from Moodle, that no AI wrote
        if not checked:
            _mark_duplicates(L, course, drafts)
        lcfg = L.config.get("latex") or {}
        if compile_ and LX.find_engine(lcfg.get("engine", "pdflatex"), lcfg.get("path", "")):
            _compile_drafts(L, drafts, images, ctx["previews"], MAX_COMPILED if checked else MAX_MOODLE_BATCH)
        for d in drafts:
            d.pop("with_images", None)
        out = {"questions": drafts, "images": len(images) if images is not None else None}
        if data.get("_repaired"):
            out["repaired"] = data["_repaired"]
        return out
    if kind == "labo":
        return {"lab": DI.lab_draft(course, data)}
    if kind == "echeancier":
        plan = DI.plan_draft(course, name or "importe", calendar or "X", data)
        return {"plan": plan.to_dict(as_groups=True)}
    if kind == "plan_de_cours":
        info = DI.course_info_draft(course, data)
        return {"course_info": info.to_dict()}
    raise DI.ImportError_(f"Type d'import inconnu : {kind}")


@router.post("/parse")
async def parse(request: Request) -> dict[str, Any]:
    """Read an AI's answer (pasted) into drafts to review, each question compiled once. Nothing is saved.
    JSON, or a form with the document (`file`) so that its images go with the questions."""
    payload, images = await _payload(request)
    ctx = _context()
    opts = _var_opts(payload)

    def work() -> dict[str, Any]:
        try:
            return _preview(str(payload.get("kind") or ""), str(payload.get("course") or ""),
                            str(payload.get("reply") or ""), str(payload.get("name") or ""),
                            str(payload.get("calendar") or ""), images, ctx, True, opts)
        except (DI.ImportError_, PL.PlanError, LB.LabError, PC.CourseInfoError, ValueError) as exc:
            raise _err(exc) from exc

    return await _run(payload.get("background"), work)


@router.post("/ics")
async def ics(file: UploadFile = File(...), course: str = Form(...), calendar: str = Form(""),
              series: str = Form("")) -> dict[str, Any]:
    """An échéancier read from a calendar file (.ics), without AI, to review: the courses found in the file, the plan,
    its calendar when a new one is made, and the dated preview. Nothing is saved (see PUT /api/plans and /api/calendars)."""
    data = await file.read(II.MAX_BYTES + 1)
    api = _api()
    cfg, store = api.lib().config, api._plans()

    def work() -> dict[str, Any]:
        calendars = []
        for code in store.calendar_codes():
            try:
                calendars.append(store.calendar(code))
            except (PL.PlanError, ValueError, OSError):
                continue
        info = (cfg.get("courses") or {}).get(course) or {}
        names = [str(info.get(k) or "") for k in ("print_code", "full_title", "title")]
        try:
            keys = json.loads(series) if series else None
            if keys is not None and not (isinstance(keys, list) and all(isinstance(k, str) for k in keys)):
                raise II.IcsError("Champ series illisible")
            return II.read_plan(data, PL.check_code(course, "Cours"), calendars=calendars, calendar=calendar, series=keys,
                                names=names, taken={n for c, n in store.plan_ids() if c == course},
                                sessions_cfg=cfg.get("sessions"))
        except (II.IcsError, PL.PlanError, ValueError) as exc:
            raise _err(exc) from exc

    return await run_in_threadpool(work)


@router.post("/save")
async def save(request: Request) -> dict[str, Any]:
    """Save what the teacher kept: questions (in my bank, « à vérifier »), a lab, an échéancier or the plan de cours."""
    payload, images = await _payload(request)
    return await run_in_threadpool(_save, payload, images, _context())


def _save(payload: dict[str, Any], images: list[DI.DocImage] | None, ctx: dict[str, Any]) -> dict[str, Any]:
    api = _api()
    kind, course = str(payload.get("kind") or ""), str(payload.get("course") or "")
    reply = str(payload.get("reply") or "")
    try:
        data = DI.parse_reply(reply)
        if kind == "questions":
            L = ctx["lib"]
            drafts = DI.question_drafts(L, course, data, images, **_var_opts(payload))
            keep = payload.get("keep")
            if isinstance(keep, list):
                drafts = [d for d in drafts if d["index"] in {int(i) for i in keep}]
            drafts = [d for d in drafts if not d.get("error")]
            if not drafts:
                raise DI.ImportError_("Aucune question à ajouter.")
            saved = DI.save_questions(L, drafts, author=ctx["author"], images=images)
            return {"saved": saved}
        if kind == "labo":
            d = DI.lab_draft(course, data)
            store = LB.LabStore(api.lib().root)
            name, n = d["name"], 1
            while store.path(course, name).exists():
                n += 1
                name = f"{d['name']}_{n}"
            lab = LB.Lab.from_dict(course, name, d["meta"], d["body"])
            store.save(lab)
            return {"saved": [lab.id]}
        if kind == "echeancier":
            name, calendar = str(payload.get("name") or ""), str(payload.get("calendar") or "")
            plan = DI.plan_draft(course, PL.check_code(name), PL.check_code(calendar, "Calendrier"), data)
            store = api._plans()
            if store.plan_path(course, plan.name).exists() and not payload.get("overwrite"):
                raise DI.ImportError_(f"Un échéancier {course}/{plan.name} existe déjà : choisissez un autre nom.")
            store.save_plan(plan)
            return {"saved": [f"{course}/{plan.name}"]}
        if kind == "plan_de_cours":
            st = PC.CourseInfoStore(api.lib().root)
            info = DI.course_info_draft(course, data, st.get(course) if st.exists(course) else None)
            st.save(info)
            return {"saved": [course]}
    except (DI.ImportError_, PL.PlanError, LB.LabError, PC.CourseInfoError, ValueError, KeyError) as exc:
        raise _err(exc) from exc
    raise HTTPException(422, f"Type d'import inconnu : {kind}")

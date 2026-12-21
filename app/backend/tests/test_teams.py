"""Co-teaching teams: several teachers on one version of a course, and a teacher per group."""
import json

import pytest

from examgen import planner as PL
from test_auth import ADMIN, csrf, env, login, new_client, signup  # noqa: F401 (fixture)

COURSE, PLAN = "203-SN3-RE", "A26-g2"
PLAN_URL = f"/api/plans/{COURSE}/{PLAN}"


def call(c, method, url, body=None, team=0, **headers):
    h = {**csrf(c), **headers, **({"X-Examgen-Space": str(team)} if team else {})}
    return c.request(method, url, json=body, headers=h)


@pytest.fixture()
def trio(env):  # noqa: F811
    """The admin (owner of the course), a colleague Marie and an outsider Luc."""
    _, app = env
    admin = new_client(app)
    assert login(admin, *ADMIN).status_code == 200
    out = [admin]
    for name, email in (("Marie Tremblay", "marie@cegep.test"), ("Luc Roy", "luc@cegep.test")):
        c = new_client(app)
        assert signup(c, name, email).status_code == 202
        uid = next(u["id"] for u in admin.get("/api/admin/users").json()["users"] if u["email"] == email)
        assert call(admin, "POST", f"/api/admin/users/{uid}/approve", {}).status_code == 200
        assert login(c, email, "a-good-password-1").status_code == 200
        c.uid = uid
        out.append(c)
    return out


def make_team(admin, *others, **kw):
    r = call(admin, "POST", "/api/teams", {"name": "SN3 A26", "course": COURSE, "plan": PLAN, "user_ids": [o.uid for o in others], **kw})
    assert r.status_code == 200, r.text
    return r.json()["team"]["id"]


def test_members_work_on_the_same_content(env, trio):  # noqa: F811
    root, _ = env
    admin, marie, luc = trio
    tid = make_team(admin, marie)
    assert (root / "equipes" / str(tid) / "echeanciers" / COURSE / f"{PLAN}.yaml").is_file()

    st = marie.get("/api/auth/state").json()
    assert [t["name"] for t in st["teams"]] == ["SN3 A26"] and not st["teams"][0]["can_manage"]
    plan = call(marie, "GET", PLAN_URL, team=tid).json()
    plan["intro"] = "Écrit par Marie"
    plan["groups"] = [{"code": str(i), "teacher": t, "meetings": plan["groups"][0]["meetings"]}
                      for i, t in ((1, "Administrateur"), (2, "Marie Tremblay"))]
    assert call(marie, "PUT", PLAN_URL, plan, team=tid).status_code == 200

    seen = call(admin, "GET", PLAN_URL, team=tid).json()
    assert seen["intro"] == "Écrit par Marie" and [g["teacher"] for g in seen["groups"]] == ["Administrateur", "Marie Tremblay"]
    row = next(p for p in call(admin, "GET", "/api/plans", team=tid).json() if p["name"] == PLAN)
    assert row["session"] == "A26" and row["teachers"] == ["Administrateur", "Marie Tremblay"]
    assert admin.get(PLAN_URL).json().get("intro") != "Écrit par Marie"   # my own copy did not change
    # the whole course came along, and new questions are for everybody
    n = len(call(admin, "GET", f"/api/questions?course={COURSE}").json()["items"])
    assert n and len(call(marie, "GET", f"/api/questions?course={COURSE}", team=tid).json()["items"]) == n
    assert call(marie, "GET", "/api/config", team=tid).json()["default_professor"] == "Marie Tremblay"
    assert admin.get("/api/auth/state").json()["teams"][0]["last_edit"]["by"] == "Marie Tremblay"


def test_outsiders_are_refused(trio):
    admin, marie, luc = trio
    tid = make_team(admin, marie)
    for r in (call(luc, "GET", PLAN_URL, team=tid), luc.get(f"/api/plans?espace={tid}"), call(luc, "PUT", PLAN_URL, {}, team=tid)):
        assert r.status_code == 403 and r.headers["x-space-denied"] == "1"
    assert call(luc, "GET", PLAN_URL, team="../1").status_code == 403
    assert call(luc, "GET", "/api/auth/state", team=tid).json()["teams"] == []
    assert call(luc, "PUT", f"/api/teams/{tid}", {"name": "Volée"}).status_code == 404
    assert call(luc, "POST", f"/api/teams/{tid}/copy", {"course": COURSE, "plan": PLAN}).status_code == 404
    assert call(marie, "PUT", f"/api/teams/{tid}", {"name": "Volée"}).status_code == 403
    assert call(marie, "DELETE", f"/api/teams/{tid}").status_code == 403
    # a removed member loses access at once
    me = admin.get("/api/auth/state").json()["user"]["id"]
    assert call(admin, "PUT", f"/api/teams/{tid}", {"members": [{"id": me, "role": "responsable"}]}).status_code == 200
    assert call(marie, "GET", PLAN_URL, team=tid).status_code == 403


def test_a_save_never_erases_a_colleagues_work(trio):
    admin, marie, _ = trio
    tid = make_team(admin, marie)
    a, m = (call(c, "GET", PLAN_URL, team=tid) for c in (admin, marie))
    assert a.headers["x-rev"] and a.headers["x-rev"] == m.headers["x-rev"]
    r = call(marie, "PUT", PLAN_URL, {**m.json(), "intro": "Marie"}, team=tid, **{"If-Match": m.headers["x-rev"]})
    assert r.status_code == 200 and r.headers["x-rev"] != m.headers["x-rev"]
    late = call(admin, "PUT", PLAN_URL, {**a.json(), "intro": "Admin"}, team=tid, **{"If-Match": a.headers["x-rev"]})
    assert late.status_code == 409 and late.json()["conflict"] and "Marie Tremblay" in late.json()["detail"]
    assert call(admin, "GET", PLAN_URL, team=tid).json()["intro"] == "Marie"
    again = call(marie, "PUT", PLAN_URL, {**r.json(), "intro": "Marie 2"}, team=tid, **{"If-Match": r.headers["x-rev"]})
    assert again.status_code == 200   # her next save starts from her own version

    q = call(admin, "GET", f"/api/questions?course={COURSE}", team=tid).json()["items"][0]
    url = f"/api/questions/{q['id']}"
    full = call(admin, "GET", url, team=tid)
    c, t, n = q["id"].split("/")
    body = {"course": c, "topic": t, "name": n, "original_id": q["id"], "meta": {**full.json()["meta"], "title": "Autre titre"},
            "body": full.json()["body"], "solution_tex": full.json()["solution_tex"], "force": True}
    keys = {"X-Rev-Key": url, "X-Rev-New": url, "If-Match": full.headers["x-rev"]}
    assert call(marie, "PUT", "/api/questions", body, team=tid, **keys).status_code == 200
    assert call(admin, "PUT", "/api/questions", body, team=tid, **keys).status_code == 409


def test_marks_stay_with_each_teacher(env, trio):  # noqa: F811
    root, _ = env
    admin, marie, _ = trio
    tid = make_team(admin, marie)
    from examgen import results as RS
    d = root / "equipes" / str(tid) / "membres" / f"u{marie.uid}"
    rs = {"id": "0123456789ab", "kind": "exam", "title": "Examen 1", "course": COURSE, "session": "A26", "professors": [],
          "groups": [], "students": [], "items": [], "created_at": "2026-10-01T00:00:00"}
    RS.Store(d).save(rs)
    assert call(marie, "GET", "/api/sauvegarde", team=tid).json()["evaluations"] == 1
    assert call(admin, "GET", "/api/sauvegarde", team=tid).json()["evaluations"] == 0
    assert call(marie, "GET", "/api/sauvegarde").json()["evaluations"] == 0
    r = call(marie, "DELETE", "/api/resultats/sets/0123456789ab", team=tid)
    assert r.status_code == 200, r.text
    assert call(admin, "GET", "/api/corbeille", team=tid).json()["items"] == []
    item = call(marie, "GET", "/api/corbeille", team=tid).json()["items"][0]
    assert call(marie, "POST", f"/api/corbeille/{item['id']}/restore", {}, team=tid).status_code == 200
    assert call(marie, "GET", "/api/sauvegarde", team=tid).json()["evaluations"] == 1


def test_own_bank_is_offered_in_the_team_and_copied(trio):
    admin, marie, _ = trio
    tid = make_team(admin, marie)
    q = call(marie, "GET", f"/api/questions?course={COURSE}").json()["items"][0]
    full = marie.get(f"/api/questions/{q['id']}").json()
    c, t, _n = q["id"].split("/")
    new = {"course": c, "topic": t, "name": "question_de_marie", "meta": {**full["meta"], "title": "De Marie"},
           "body": full["body"] + "\n% à moi", "solution_tex": full["solution_tex"], "force": True}
    assert call(marie, "PUT", "/api/questions", new).status_code == 200
    mine = [x for x in call(marie, "GET", f"/api/questions?course={COURSE}&scope=shared", team=tid).json()["items"]]
    assert [x["shared_by"] for x in mine] == ["Ma banque personnelle"]
    assert not call(admin, "GET", f"/api/questions?course={COURSE}&scope=shared", team=tid).json()["items"]
    # a quiz that uses it brings it to the team, where every member sees it
    r = call(marie, "PUT", f"/api/quizzes/{COURSE}/essai", {"title": "Essai", "questions": [mine[0]["id"]]}, team=tid)
    assert r.status_code == 200 and "__p" not in json.dumps(r.json()["questions"])
    assert call(admin, "GET", f"/api/questions/{c}/{t}/question_de_marie", team=tid).status_code == 200


def test_sharing_of_my_own_items_is_untouched_by_the_team(trio):
    admin, marie, _ = trio
    tid = make_team(admin, marie)
    q = admin.get(f"/api/questions?course={COURSE}").json()["items"][0]["id"]
    assert call(admin, "PUT", "/api/shares", {"target": q, "audience": "all"}).status_code == 200
    assert call(admin, "DELETE", f"/api/questions/{q}", team=tid).status_code == 200
    assert [s["target"] for s in admin.get("/api/shares").json()["shares"]] == [q]
    assert admin.get(f"/api/questions/{q}").status_code == 200
    assert call(admin, "GET", "/api/shares", team=tid).status_code == 400


def test_remove_mine_copy_back_leave_and_dissolve(env, trio):  # noqa: F811
    root, _ = env
    admin, marie, luc = trio
    tid = make_team(admin, marie, luc, remove_mine=True)
    assert admin.get(PLAN_URL).status_code == 404
    assert admin.get("/api/corbeille").json()["items"][0]["kind"] == "plan"
    r = call(admin, "POST", f"/api/teams/{tid}/copy", {"course": COURSE, "plan": PLAN})
    assert r.status_code == 200 and admin.get(PLAN_URL).status_code == 200
    # the last person in charge leaves: someone else takes over
    assert call(admin, "POST", f"/api/teams/{tid}/leave").status_code == 200
    team = marie.get("/api/auth/state").json()["teams"][0]
    assert team["can_manage"] and len(team["members"]) == 2
    assert call(marie, "DELETE", f"/api/teams/{tid}").status_code == 200
    assert luc.get("/api/auth/state").json()["teams"] == []
    assert not (root / "equipes" / str(tid)).exists() and list((root / "equipes" / ".archives").iterdir())


def test_public_links_of_a_team(trio, in_session, env):  # noqa: F811
    root, _ = env
    admin, marie, _ = trio
    tid = make_team(admin, marie)
    from examgen import auth, slides as SL
    import datetime as dt
    d = root / "equipes" / str(tid) / "slides" / COURSE
    d.mkdir(parents=True, exist_ok=True)
    (d / "c1.pdf").write_bytes(b"%PDF-1.4 equipe")
    tok = SL.public_token(auth.base_root(), -tid, COURSE, "c1.pdf", dt.date(2026, 12, 18))
    assert admin.get(f"/api/public/slides/-{tid}/{COURSE}/{tok}/c1.pdf").content == b"%PDF-1.4 equipe"
    assert admin.get(f"/api/public/slides/{tid}/{COURSE}/{tok}/c1.pdf").status_code == 404


def test_no_teams_when_the_bank_is_common(env, monkeypatch):  # noqa: F811
    _, app = env
    c = new_client(app)
    login(c, *ADMIN)
    monkeypatch.setenv("EXAMGEN_LIBRARY_MODE", "shared")
    assert call(c, "POST", "/api/teams", {"name": "SN3", "course": COURSE, "plan": PLAN}).status_code == 404
    assert c.get("/api/auth/state").json()["teams"] is None


def test_teacher_of_each_group():
    d = {"calendar": "A26", "teacher": "Jo", "groups": [{"code": "1", "teacher": " Marie  Tremblay "}, {"code": "2"}], "sessions": []}
    p = PL.CoursePlan.from_dict("203-SN1-RE", "A26", d)
    assert p.group_teachers == ["Marie Tremblay", "Jo"]
    assert PL.CoursePlan.from_dict("203-SN1-RE", "A26", p.to_dict()).groups[0].teacher == "Marie Tremblay"
    cal = PL.Calendar.from_dict("A26", {"start": "2026-08-20", "end": "2026-12-11"})
    assert "Enseignant : Marie Tremblay" in PL.plan_tex(cal, p.for_group("1"), "A26")
    assert "Enseignant" not in PL.plan_tex(cal, p.for_group("2"), "A26")
    one = PL.CoursePlan.from_dict("203-SN1-RE", "A26", {"calendar": "A26", "groups": [{"code": "1", "teacher": "Marie"}]})
    assert one.to_dict()["groups"][0]["teacher"] == "Marie"   # not lost in the one-group form of the file

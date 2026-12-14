import os
import subprocess
from datetime import date

from PIL import Image, ImageDraw

from devlog import screens

DAY = date(2026, 12, 14)


def _png(path, text="", noise=0):
    im = Image.new("RGB", (390, 844), "#1b1c1f")
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, 370, 120], fill="#f2c14e")
    if text:  # 새 버튼 하나
        d.rectangle([40, 400, 240, 440], fill="#f2c14e")
    for i in range(noise):  # 글자 안티에일리어싱처럼 몇 픽셀만 흔들린다
        im.putpixel((i, 800), (255, 255, 255))
    im.save(path)
    return path


def test_keep_changed_copies_new_and_changed_but_not_same(tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    _png(dest / "same.png")
    _png(dest / "changed.png")
    _png(dest / "tiny.png")
    old = {p.name: p.stat().st_mtime_ns for p in dest.iterdir()}
    new = tmp_path / "new"
    new.mkdir()
    shots = [_png(new / "same.png"), _png(new / "changed.png", "새 버튼"), _png(new / "tiny.png", noise=5),
             _png(new / "fresh.png")]

    kept = screens.keep_changed(shots, dest)

    assert sorted(p.name for p in kept) == ["changed.png", "fresh.png"]
    assert (dest / "same.png").stat().st_mtime_ns == old["same.png"]  # 그대로인 화면은 그날 재료가 되지 않는다
    assert (dest / "tiny.png").stat().st_mtime_ns == old["tiny.png"]


def test_same_differs_on_size(tmp_path):
    a = _png(tmp_path / "a.png")
    Image.new("RGB", (100, 100)).save(tmp_path / "b.png")
    assert not screens.same(a, tmp_path / "b.png")


def _git_repo(tmp_path, files_by_time):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for when, path in files_by_time:
        f = tmp_path / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(when)
        subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
        subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-m", path],
                       env={**env, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}, check=True)


def test_frontend_changed_only_counts_that_day_and_folder(tmp_path):
    _git_repo(tmp_path, [
        ("2026-12-13T23:30:00+09:00", "frontend/app/page.tsx"),  # 전날
        ("2026-12-14T10:00:00+09:00", "devlog/make.py"),
        ("2026-12-15T09:00:00+09:00", "frontend/lib/api.ts"),  # 다음 날
    ])
    assert not screens.frontend_changed(tmp_path, DAY)
    assert screens.frontend_changed(tmp_path, date(2026, 12, 13))


def test_refresh_skips_without_frontend_change(monkeypatch, tmp_path):
    monkeypatch.setattr(screens, "frontend_changed", lambda root, day, run: False)
    monkeypatch.setattr(screens, "capture", lambda *a: (_ for _ in ()).throw(AssertionError("찍으면 안 된다")))
    assert screens.refresh(tmp_path, DAY) == []


def test_refresh_skips_without_capture_venv(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(screens, "frontend_changed", lambda root, day, run: True)
    monkeypatch.setattr(screens, "CAPTURE_PY", tmp_path / "없음" / "python")
    assert screens.refresh(tmp_path, DAY) == []
    assert "devlog/capture/.venv 없음" in capsys.readouterr().out


def test_media_makes_people_free_placeholders(tmp_path):
    folder = screens.media(tmp_path / "media")
    names = sorted(p.name for p in folder.iterdir())
    for n in ("source.mp4", "short-1.mp4", "short-2.mp4", "short-3.mp4", "person-1.png", "person-2.png", "person-3.png"):
        assert n in names
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(folder / "source.mp4")], capture_output=True, text=True, check=True).stdout
    assert float(dur) >= 118  # 예시 숏폼 시간(최대 118초)이 원본 안에 있어야 한다


def test_copy_leaves_env_files_and_build_output_behind(tmp_path):
    fe = tmp_path / "frontend"
    for f in ("app/page.tsx", ".env.local", ".env.example", "node_modules/x/index.js", ".next/build-id", "package.json"):
        (fe / f).parent.mkdir(parents=True, exist_ok=True)
        (fe / f).write_text("x")
    out = screens._copy(fe, tmp_path / "copy")
    files = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())
    assert files == ["app/page.tsx", "package.json"]

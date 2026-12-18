# /// script
# requires-python = ">=3.10"
# dependencies = ["pytest", "yt-dlp[default]>=2026.12.12", "requests>=2.32"]
# ///
"""Run with: uv run test_youtube_audio_cleaner.py"""

import array
import json
import subprocess
import sys

import pytest

import youtube_audio_cleaner as yac
from youtube_audio_cleaner import CleanerError, RetryableError, Segment

A, B, DASHED = "dQw4w9WgXcQ", "abcdefghijk", "-rcdefghijk"


def track(url="https://x/?lang=a"):
    return [{"ext": "vtt", "url": "v"}, {"ext": "json3", "url": url}]


def test_parse_video_ids_accepts_ids_and_urls():
    values = [f"{A},{B}", f"https://www.youtube.com/watch?list=PL1&v={A}&t=5", f"https://youtu.be/{DASHED}?si=x"]
    assert yac.parse_video_ids(values) == [A, B, DASHED]


@pytest.mark.parametrize("bad", ["short", "https://example.com/abcdefghijk", A + "x"])
def test_parse_video_ids_rejects_garbage(bad):
    with pytest.raises(ValueError):
        yac.parse_video_ids([bad])


def test_args_accept_ids_starting_with_dash():
    args = yac.parse_args([DASHED, "--effort", "low", A, "-r"])
    assert args.videos == [DASHED, A]
    assert args.review and args.effort == "low"


def test_args_ask_when_no_id_given(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: f"{A} {B}")
    assert yac.parse_args([]).videos == [A, B]


@pytest.mark.parametrize("info, expected", [
    ({"language": "ru", "subtitles": {"en": track(), "ru": track()}, "automatic_captions": {"ru": track()}},
     ("ru", "manual")),
    ({"language": "ru", "subtitles": {"en": track()}, "automatic_captions": {"ru-orig": track()}},
     ("ru-orig", "auto")),
    ({"language": "en", "subtitles": {"de": track(), "en-US": track()},
      "automatic_captions": {"ru": track("https://x/?lang=en&tlang=ru"), "en": track()}}, ("en-US", "manual")),
    ({"language": "en", "subtitles": {"de": track()}, "automatic_captions": {"en": track()}}, ("en", "auto")),
    ({"language": None, "subtitles": {"de": track()}}, ("de", "manual")),
])
def test_subtitle_priority(info, expected):
    assert yac.choose_subtitles(info)[:2] == expected


def test_machine_translation_is_never_used():
    info = {"language": "en", "automatic_captions": {"ru": track("https://x/?lang=en&tlang=ru")}}
    assert yac.choose_subtitles(info) is None


@pytest.fixture
def fake_download(tmp_path, monkeypatch):
    """Replace yt-dlp: the first `failures` downloads are refused. Returns the formats tried."""
    def install(failures):
        formats = []

        class FakeYDL:
            def __init__(self, options): self.options = options
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def download(self, urls):
                formats.append(self.options["format"])
                if len(formats) <= failures:
                    raise yac.yt_dlp.utils.DownloadError("\x1b[0;31mERROR:\x1b[0m HTTP Error 403: Forbidden")
                (tmp_path / f"{A}.mp4").touch()

        monkeypatch.setattr(yac.yt_dlp, "YoutubeDL", FakeYDL)
        monkeypatch.setattr(yac.time, "sleep", lambda _: None)
        return formats
    return install


@pytest.mark.parametrize("failures, expected", [
    (0, [yac.DIRECT_FORMAT]),
    (1, [yac.DIRECT_FORMAT] * 2),
    (2, [yac.DIRECT_FORMAT] * 2 + [yac.HLS_FORMAT]),
    (3, [yac.DIRECT_FORMAT] * 2 + [yac.HLS_FORMAT, yac.DIRECT_FORMAT]),
])
def test_refused_downloads_alternate_between_methods(fake_download, tmp_path, failures, expected):
    formats = fake_download(failures)
    assert yac.download_video(A, tmp_path, 1080).exists()
    assert formats == expected


def test_download_reports_every_method_that_failed(fake_download, tmp_path):
    fake_download(len(yac.DOWNLOAD_ATTEMPTS))
    with pytest.raises(CleanerError, match="^direct: HTTP Error 403: Forbidden; HLS: HTTP Error 403: Forbidden$"):
        yac.download_video(A, tmp_path, 1080)


def test_partial_downloads_are_removed_after_fallback(fake_download, tmp_path):
    fake_download(2)
    keep = {f"{A}.fr.json3", f"{A}_delete.txt", f"{B}.f299.mp4"}
    for name in keep | {f"{A}.f299.mp4", f"{A}.f140-3.m4a.part"}:
        (tmp_path / name).touch()
    yac.download_video(A, tmp_path, 1080)
    assert {p.name for p in tmp_path.iterdir()} == keep | {f"{A}.mp4"}


def test_segments_end_where_next_starts():
    data = {"events": [
        {"tStartMs": 0, "dDurationMs": 99000},
        {"tStartMs": 1000, "dDurationMs": 5000, "segs": [{"utf8": "пью"}, {"utf8": " Solgar"}]},
        {"tStartMs": 2000, "segs": [{"utf8": "\n"}]},
        {"tStartMs": 4000, "dDurationMs": 1000, "segs": [{"utf8": "two\nlines"}]},
        {"tStartMs": 4000, "dDurationMs": 1000, "segs": [{"utf8": "same time"}]},
        {"tStartMs": 9000, "dDurationMs": 1000, "segs": [{"utf8": "last"}]},
    ]}
    assert yac.parse_segments(data, 20000) == [
        Segment(1000, 4000, "пью Solgar"), Segment(4000, 9000, "two lines"),
        Segment(4000, 9000, "same time"), Segment(9000, 20000, "last"),
    ]


def test_parse_mentions():
    content = json.dumps({"mentions": [
        {"segment": 3, "brand": "Solgar"}, {"segment": 1, "brand": "NOW"}, {"segment": 3, "brand": "Solgar"}]})
    assert yac.parse_mentions(content, 3) == {0: ["NOW"], 2: ["Solgar"]}
    for bad in (content, "not json", "[]"):
        with pytest.raises(RetryableError):
            yac.parse_mentions(bad, 2)


def test_llm_is_retried_three_times(monkeypatch):
    calls = []

    def fail(payload, key):
        calls.append(payload)
        raise RetryableError("busy")

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr(yac, "call_openrouter", fail)
    monkeypatch.setattr(yac.time, "sleep", lambda _: None)
    with pytest.raises(RetryableError):
        yac.find_brands("t", [Segment(0, 1, "x")], "m", "max")
    assert len(calls) == 4
    assert calls[0]["reasoning"] == {"effort": "max"}


def test_default_effort_is_medium():
    assert yac.parse_args([A]).effort == "medium"


def test_openrouter_request_identifies_the_app(monkeypatch):
    sent = {}

    class Response:
        ok = True

        def json(self):
            return {"choices": [{"finish_reason": "stop", "message": {"content": "answer"}}]}

    def post(url, **kwargs):
        sent.update(kwargs)
        return Response()

    monkeypatch.setattr(yac.requests, "post", post)
    assert yac.call_openrouter({}, "key") == "answer"
    assert sent["headers"]["Authorization"] == "Bearer key"
    assert sent["headers"]["X-OpenRouter-Title"] == "YouTube Audio Cleaner"
    assert sent["headers"]["HTTP-Referer"]


def test_delete_file_round_trip(tmp_path):
    path = tmp_path / "x_delete.txt"
    yac.write_delete_file(path, [Segment(192480, 196920, "магний от Solgar"), Segment(3600000, 3600001, "b")])
    assert path.read_text(encoding="utf-8").splitlines()[0] == "00:03:12.480-00:03:16.920 магний от Solgar"
    assert yac.read_delete_file(path) == [(192480, 196920), (3600000, 3600001)]


def test_delete_file_accepts_hand_edits(tmp_path):
    path = tmp_path / "x_delete.txt"
    path.write_text("\ufeff00:00:01 - 00:00:02,5\n\n", encoding="utf-8")
    assert yac.read_delete_file(path) == [(1000, 2500)]


@pytest.mark.parametrize("row", ["oops", "00:00:05.000-00:00:04.000 x", "00:00:05.000 x"])
def test_broken_row_reports_line_number(tmp_path, row):
    path = tmp_path / "x_delete.txt"
    path.write_text(f"00:00:01.000-00:00:02.000 ok\n{row}\n", encoding="utf-8")
    with pytest.raises(CleanerError, match="line 2"):
        yac.read_delete_file(path)


def test_merge_intervals():
    assert yac.merge_intervals([(5, 6), (1, 3), (3, 4), (1, 2)]) == [(1, 4), (5, 6)]


@pytest.fixture
def tone(tmp_path):
    """A 4-second video with a constant tone, already 'downloaded'."""
    path = tmp_path / f"{A}.mp4"
    yac.run_tool(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=4:s=160x120",
                  "-f", "lavfi", "-i", "sine=d=4:r=48000", "-c:a", "aac", str(path)])
    return path


def peak(path, start, end):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "48000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    samples = array.array("h", raw)[int(start * 48000):int(end * 48000)]
    return max(abs(s) for s in samples)


def test_reviewed_file_controls_muting(tone, tmp_path, monkeypatch):
    delete_path = tmp_path / f"{A}_delete.txt"
    delete_path.write_text("", encoding="utf-8")
    prompts = []

    def edit_during_pause(prompt):
        prompts.append(prompt)
        delete_path.write_text("00:00:01.000-00:00:02.000 x", encoding="utf-8")

    monkeypatch.setattr("builtins.input", edit_during_pause)
    assert yac.main([A, "-r", "--output-dir", str(tmp_path)]) == 0
    assert prompts == [f"Please check {delete_path} and press enter"]

    result = tmp_path / f"{A}_modified.mp4"
    assert peak(result, 0.5, 0.95) > 1000
    assert peak(result, 1.03, 1.97) < 20
    assert peak(result, 2.05, 3.5) > 1000
    assert abs(yac.video_duration(result) - yac.video_duration(tone)) < 50


def test_empty_list_creates_no_video(tone, tmp_path):
    (tmp_path / f"{A}_delete.txt").write_text("", encoding="utf-8")
    assert yac.main([A, "--output-dir", str(tmp_path)]) == 0
    assert not (tmp_path / f"{A}_modified.mp4").exists()


def test_failed_video_does_not_stop_the_next(tone, tmp_path, capsys):
    (tmp_path / f"{B}_delete.txt").write_text("broken", encoding="utf-8")
    (tmp_path / f"{B}.mp4").write_bytes(b"")
    (tmp_path / f"{A}_delete.txt").write_text("00:00:01-00:00:02 x", encoding="utf-8")
    assert yac.main([B, A, "--output-dir", str(tmp_path)]) == 1
    assert (tmp_path / f"{A}_modified.mp4").exists()
    assert f"{B}: FAILED" in capsys.readouterr().out


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q", "-p", "no:cacheprovider"]))

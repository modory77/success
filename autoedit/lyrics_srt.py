"""음원 + 가사 -> 가사 줄 기준 SRT. 사용: python -m autoedit.lyrics_srt 음원.wav [가사.txt] [-o 폴더]

음원을 Whisper 로 전사(단어 타임스탬프)한 뒤, 가사 글자열을 전사 글자열에 맞춰(정렬) 줄마다 시작/끝 시간을 정한다.
인식이 틀린 부분은 가사가 정답이므로, 맞춘 글자 사이를 시간으로 보간한다.
"""
import argparse
import bisect
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

from .common import cuda_ok, load_audio, log

AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".aac", ".ogg", ".mp4", ".mov", ".mkv", ".webm"}
_SECTION = re.compile(r"^\s*[\[\(].*[\]\)]\s*$")  # [Verse 1] 같은 구간 표시 줄은 자막에서 뺀다
_NORM = re.compile(r"[\W_]+", re.UNICODE)  # 공백/문장부호 제거 (한글·영문·숫자만 남김)


def read_lyrics(path: Path) -> list[str]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    lines = [ln.strip() for ln in text.splitlines()]
    return [ln for ln in lines if ln and not _SECTION.match(ln)]


def _norm(s: str) -> str:
    return _NORM.sub("", s).lower()


def align(lines: list[str], words: list[dict], total: float, min_block: int = 2):
    """lines: 가사 줄, words: [{s,e,w}], total: 음원 길이(초) -> [(start, end)] (줄마다)."""
    # 전사 글자별 시간 (단어 구간을 글자 수로 균등 분할)
    t_chars, t_times = [], []
    for w in words:
        txt = _norm(w["w"])
        if not txt:
            continue
        step = (w["e"] - w["s"]) / len(txt)
        for i, ch in enumerate(txt):
            t_chars.append(ch)
            t_times.append((w["s"] + i * step, w["s"] + (i + 1) * step))
    # 가사 글자와 줄 경계
    l_chars, bounds = [], []
    for ln in lines:
        n = _norm(ln)
        bounds.append((len(l_chars), len(l_chars) + len(n)))
        l_chars.extend(n)
    if not l_chars:
        raise RuntimeError("가사에 글자가 없습니다.")
    if not t_chars:
        raise RuntimeError("음원에서 인식된 말이 없습니다. (소리가 너무 작거나 언어 설정이 다른지 확인)")

    sm = SequenceMatcher(None, l_chars, t_chars, autojunk=False)
    anchors = {}  # 가사 글자 위치 -> (시작, 끝)
    for b in sm.get_matching_blocks():
        if b.size >= min_block:
            for k in range(b.size):
                anchors[b.a + k] = t_times[b.b + k]
    if not anchors:
        raise RuntimeError("가사와 인식 결과가 거의 겹치지 않습니다. 가사 파일이나 언어(--lang)를 확인하세요.")
    keys = sorted(anchors)
    matched = len(keys) / len(l_chars)
    log(f"      가사 글자 {matched:.0%} 가 인식 결과와 일치")

    durs = sorted(b - a for a, b in anchors.values())
    cd = max(durs[len(durs) // 2], 0.05)  # 맞춘 글자의 평균(중앙값) 길이

    def pos(i: int, end: bool) -> float:
        """가사 글자 i 의 시작(end=False)/끝 시간. 일치하지 않는 글자는 앞뒤 기준점 사이를 보간."""
        if i in anchors:
            return anchors[i][1 if end else 0]
        j = bisect.bisect_left(keys, i)
        lo = keys[j - 1] if j > 0 else None
        hi = keys[j] if j < len(keys) else None
        t_lo = anchors[lo][1] if lo is not None else 0.0
        t_hi = anchors[hi][0] if hi is not None else total
        a = lo if lo is not None else -1
        b = hi if hi is not None else len(l_chars)
        g = max(b - a - 1, 1)  # 기준점 사이의 불일치 글자 수
        n = i - a - 1
        return t_lo + (t_hi - t_lo) * (n + (1 if end else 0)) / g

    spans = []
    for s, e in bounds:
        if e <= s:  # 글자가 없는 줄(기호만)
            spans.append(None)
            continue
        inside = [k for k in keys if s <= k < e]
        if not inside:  # 한 글자도 못 맞춘 줄 -> 앞뒤 기준점 사이 보간
            spans.append([pos(s, False), pos(e - 1, True)])
            continue
        # 맞춘 글자 구간에서 시작하고, 못 맞춘 앞/뒤 글자는 평균 글자 길이만큼만 바깥으로 늘린다 (긴 무음까지 끌려가지 않게)
        t0 = anchors[inside[0]][0] - (inside[0] - s) * cd
        t1 = anchors[inside[-1]][1] + (e - 1 - inside[-1]) * cd
        spans.append([max(t0, 0.0), min(t1, total)])
    # 정리: 시간 순서 보장, 너무 짧은 줄 늘리기, 다음 줄과 겹침 제거
    prev_end = 0.0
    last = None
    for sp in spans:
        if sp is None:
            continue
        sp[0] = max(sp[0], prev_end)
        sp[1] = max(sp[1], sp[0] + 0.5)
        prev_end = sp[1]
        last = sp
    for k, sp in enumerate(spans):
        if sp is None:
            continue
        nxt = next((x for x in spans[k + 1:] if x is not None), None)
        if nxt is not None and sp[1] > nxt[0]:
            sp[1] = max(sp[0] + 0.2, nxt[0] - 0.02)
    # 기호만 있는 줄은 앞 줄 끝과 다음 줄 시작 사이에 둔다
    out, cursor = [], 0.0
    for sp in spans:
        if sp is None:
            out.append((cursor, cursor + 0.5))
        else:
            out.append((sp[0], sp[1]))
            cursor = sp[1]
    return out


def _ts(t: float) -> str:
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(path: Path, lines: list[str], spans) -> None:
    out = []
    for i, (ln, (s, e)) in enumerate(zip(lines, spans), 1):
        out.append(f"{i}\n{_ts(s)} --> {_ts(e)}\n{ln}\n")
    path.write_text("\n".join(out), encoding="utf-8")


def _transcribe(audio, model_name: str, lang: str, lyrics: list[str]):
    from faster_whisper import WhisperModel
    prompt = " ".join(lyrics)[:400]  # 가사를 힌트로 줘서 인식률을 올린다

    def once(device, compute):
        model = WhisperModel(model_name, device=device, compute_type=compute)
        segs, _ = model.transcribe(audio, language=lang, word_timestamps=True, beam_size=5,
                                   vad_filter=False, condition_on_previous_text=False,
                                   initial_prompt=prompt, temperature=0.0)
        words = []
        for s in segs:
            for w in s.words or []:
                words.append({"s": w.start, "e": w.end, "w": w.word.strip()})
        return words

    if cuda_ok():
        try:
            return once("cuda", "float16")
        except Exception as e:
            log(f"      GPU 사용 불가({type(e).__name__}) -> CPU로 진행합니다")
    return once("cpu", "int8")


def make_srt(audio_path: Path, lyrics_path: Path, out_dir: Path, model: str, lang: str) -> Path:
    lines = read_lyrics(lyrics_path)
    if not lines:
        raise RuntimeError(f"가사 파일이 비어 있습니다: {lyrics_path}")
    log(f"      가사 {len(lines)}줄 ({lyrics_path.name})")
    audio = load_audio(audio_path)
    log(f"음성 인식 중... (모델: {model})")
    words = _transcribe(audio, model, lang, lines)
    spans = align(lines, words, len(audio) / 16000)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{audio_path.stem}.srt"
    write_srt(out, lines, spans)
    return out


def main():
    from .config import merge
    cfg = merge({})
    ap = argparse.ArgumentParser(prog="autoedit.lyrics_srt", description="음원 + 가사 -> 가사 기준 SRT")
    ap.add_argument("files", nargs="+", type=Path, help="음원 파일과 가사(.txt). 가사를 생략하면 같은 폴더의 <음원이름>.txt 또는 가사.txt")
    ap.add_argument("-o", "--out-dir", type=Path, default=Path("output"))
    ap.add_argument("--model", default=cfg.get("whisper_model", "large-v3"))
    ap.add_argument("--lang", default=cfg.get("language", "ko"))
    a = ap.parse_args()
    audios = [f for f in a.files if f.suffix.lower() in AUDIO_EXTS]
    txts = [f for f in a.files if f.suffix.lower() == ".txt"]
    if not audios:
        sys.exit("음원 파일이 없습니다.")
    fail = 0
    for au in audios:
        lyr = txts[0] if txts else next((p for p in (au.with_suffix(".txt"), au.with_name("가사.txt")) if p.exists()), None)
        try:
            if lyr is None:
                raise RuntimeError("가사 파일(.txt)을 찾을 수 없습니다. 음원과 같은 폴더에 가사.txt 를 두거나 함께 끌어다 놓으세요.")
            log(f"SRT 만드는 중: {au.name}")
            log(f"완료: {make_srt(au, lyr, a.out_dir, a.model, a.lang)}")
        except Exception as e:
            fail += 1
            log(f"실패({au.name}): {e}")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()

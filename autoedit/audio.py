"""영상/오디오 파일에서 오디오만 추출한다. 사용: python -m autoedit.audio 파일... [-f mp3|m4a|wav|flac] [-o 폴더]"""
import argparse
import sys
from pathlib import Path

from .common import log, run_ffmpeg

CODECS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    "m4a": ["-c:a", "aac", "-b:a", "192k"],
    "wav": ["-c:a", "pcm_s16le"],
    "flac": ["-c:a", "flac"],
}


def extract_audio(src: Path, out_dir: Path, fmt: str = "mp3") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{src.stem}.{fmt}"
    run_ffmpeg(["-i", str(src), "-vn", *CODECS[fmt], str(out)])
    return out


def main():
    ap = argparse.ArgumentParser(prog="autoedit.audio", description="영상에서 오디오만 추출")
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("-f", "--format", default="mp3", choices=list(CODECS))
    ap.add_argument("-o", "--out-dir", type=Path, default=Path("output"), help="저장 폴더 (기본: output)")
    a = ap.parse_args()
    fail = 0
    for f in a.files:
        try:
            log(f"추출 중: {f.name}")
            log(f"완료: {extract_audio(f, a.out_dir, a.format)}")
        except Exception as e:
            fail += 1
            log(f"실패({f.name}): {e}")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()

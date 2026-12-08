"""inbox_audio/ 폴더를 감시하다가 파일이 들어오면 오디오만 추출 -> output/ 저장, 원본은 inbox_audio/done/ 으로 이동."""
import shutil
import sys
import time
from pathlib import Path

from autoedit.audio import CODECS, extract_audio

ROOT = Path(__file__).resolve().parent
INBOX, DONE, OUT = ROOT / "inbox_audio", ROOT / "inbox_audio" / "done", ROOT / "output"
EXTS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg"}
POLL = 5  # 초
FMT = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in CODECS else "mp3"


def stable(p: Path) -> bool:
    """파일 복사가 끝났는지(크기가 안 변하는지) 확인."""
    try:
        a = p.stat().st_size
        time.sleep(POLL)
        return a > 0 and a == p.stat().st_size
    except OSError:
        return False


def process(p: Path):
    print(f"\n=== 추출 시작: {p.name} ===", flush=True)
    try:
        out = extract_audio(p, OUT, FMT)
        shutil.move(str(p), str(DONE / p.name))
        print(f"=== 완료: {out} (원본은 inbox_audio/done 으로 이동) ===", flush=True)
    except Exception as e:
        failed = p.with_name(p.name + ".failed")
        p.rename(failed)
        print(f"=== 실패: {p.name} -> {failed.name} 로 표시 ({e}) ===", flush=True)


def main():
    for d in (INBOX, DONE, OUT):
        d.mkdir(parents=True, exist_ok=True)
    print(f"감시 중: {INBOX}\n파일을 이 폴더에 넣으면 {FMT} 로 추출해 output 에 저장합니다. (종료: Ctrl+C)", flush=True)
    while True:
        for p in sorted(INBOX.iterdir()):
            if p.is_file() and p.suffix.lower() in EXTS and stable(p):
                process(p)
        time.sleep(POLL)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("종료합니다.")

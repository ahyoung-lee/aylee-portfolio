"""웹용 이미지 자동 압축.

포트폴리오 폴더에 새로 넣은 큰 JPG를 사이트 빌드 전에 웹용으로 줄인다.
원본 파일을 그 자리에서 덮어쓰므로, 원본은 따로 보관해 둔다는 전제다.

- 500KB 이하 JPG, GIF(움짤), PNG는 건드리지 않는다.
- 가로 2000px 초과는 2000px로 줄이고, CMYK(인쇄용)는 웹용 RGB로 바꾼다.
- 품질 82로 다시 저장해서 10% 이상 작아질 때만 바꾼다.
- 이미 처리한 파일은 optimized_images.json에 지문(sha1)을 남겨 다시 압축하지 않는다.
"""
import hashlib
import io
import json
import os

from PIL import Image, ImageCms, ImageOps

MIN_BYTES = 500_000
MAX_WIDTH = 2000
QUALITY = 82
SKIP_DIRS = {'.git', '_site', 'agent_core', 'templates', 'mainbg'}
MANIFEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'optimized_images.json')


def _sha1(path):
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _load_manifest():
    try:
        with open(MANIFEST, 'r', encoding='utf-8') as f:
            return set(json.load(f))
    except (FileNotFoundError, ValueError):
        return set()


def _save_manifest(hashes):
    with open(MANIFEST, 'w', encoding='utf-8') as f:
        json.dump(sorted(hashes), f, indent=0)


def _large_jpgs(root_dir):
    for d, dirs, files in os.walk(root_dir):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith('.')]
        for name in files:
            if name.lower().endswith(('.jpg', '.jpeg')):
                path = os.path.join(d, name)
                if os.path.getsize(path) > MIN_BYTES:
                    yield path


def _encode_for_web(path):
    im = Image.open(path)
    icc = im.info.get('icc_profile')
    im = ImageOps.exif_transpose(im)
    if im.mode == 'CMYK':
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc)) if icc else None
            if src is None:
                raise ValueError
            im = ImageCms.profileToProfile(im, src, ImageCms.createProfile('sRGB'), outputMode='RGB')
        except Exception:
            im = im.convert('RGB')
        icc = None
    elif im.mode != 'RGB':
        im = im.convert('RGB')
    if im.width > MAX_WIDTH:
        im = im.resize((MAX_WIDTH, round(im.height * MAX_WIDTH / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    options = dict(quality=QUALITY, optimize=True, progressive=True)
    if icc:
        options['icc_profile'] = icc
    im.save(buf, 'JPEG', **options)
    return buf.getvalue()


def optimize_images(root_dir):
    """새로 들어온 큰 JPG를 압축한다. 압축한 파일 수를 돌려준다."""
    done = _load_manifest()
    changed = 0
    for path in _large_jpgs(root_dir):
        digest = _sha1(path)
        if digest in done:
            continue
        before = os.path.getsize(path)
        try:
            data = _encode_for_web(path)
        except Exception as e:
            print(f"[Warning] Could not optimize {path}: {e}")
            continue
        if len(data) < before * 0.9:
            with open(path, 'wb') as f:
                f.write(data)
            digest = hashlib.sha1(data).hexdigest()
            changed += 1
            print(f"[Optimize] {os.path.relpath(path, root_dir)}: "
                  f"{before / 1e6:.1f}MB -> {len(data) / 1e6:.1f}MB")
        done.add(digest)
    _save_manifest(done)
    return changed


def mark_current_as_optimized(root_dir):
    """지금 있는 큰 JPG를 모두 '처리 완료'로 기록한다 (처음 한 번만)."""
    done = _load_manifest()
    for path in _large_jpgs(root_dir):
        done.add(_sha1(path))
    _save_manifest(done)
    return len(done)


if __name__ == '__main__':
    root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    print(f"[Info] Optimized {optimize_images(root)} image(s).")

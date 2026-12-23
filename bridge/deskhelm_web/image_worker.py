"""一次性解码进程；只从标准输入读取已经授权的图片。"""

from io import BytesIO
import resource
import sys


def main() -> int:
    resource.setrlimit(resource.RLIMIT_AS, (384 << 20, 384 << 20))
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return 2
    with Image.open(BytesIO(sys.stdin.buffer.read(8 << 20)), formats=("JPEG", "PNG", "WEBP", "GIF")) as image:
        if max(image.size) > 8192 or image.width * image.height > 16_777_216:
            return 1
        image.load()
        if sys.argv[1] == "thumb":
            image.thumbnail((640, 640))
            preview = ImageOps.exif_transpose(image).convert("RGBA")
            preview.info.clear()
            preview.save(sys.stdout.buffer, format="PNG")
    return 0


if __name__ == "__main__":
    sys.exit(main())

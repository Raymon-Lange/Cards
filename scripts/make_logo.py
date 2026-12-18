"""Make the game's logo images from the repo-root assets/logo.png.

The source has an opaque black background around the sticker. This makes the
black that touches the corners transparent (the white sticker outline stops it,
so black inside the picture stays) and writes scaled copies into assets/.

Run from Cards/:  SDL_VIDEODRIVER=dummy python3 scripts/make_logo.py
"""
import os

import pygame

SRC = os.path.join("..", "assets", "logo.png")
OUT = "assets"
SIZES = {"logo.png": 512, "logo-icon.png": 64}


def transparent_background(img):
    """Return a copy of img with corner-connected near-black pixels made transparent."""
    w, h = img.get_size()
    dark = pygame.mask.from_threshold(img, (0, 0, 0, 255), (40, 40, 40, 255))
    background = pygame.mask.Mask((w, h))
    for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if dark.get_at(corner):
            background.draw(dark.connected_component(corner), (0, 0))
    out = img.convert_alpha()
    keep = background.copy()
    keep.invert()
    alpha = keep.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
    out.blit(alpha, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return out


def main():
    pygame.init()
    pygame.display.set_mode((1, 1))
    logo = transparent_background(pygame.image.load(SRC))
    for name, size in SIZES.items():
        path = os.path.join(OUT, name)
        pygame.image.save(pygame.transform.smoothscale(logo, (size, size)), path)
        print("wrote", path)


if __name__ == "__main__":
    main()

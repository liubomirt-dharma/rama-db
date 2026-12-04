"""Bake the localized movement from the original painting. Requires NumPy, SciPy and Pillow."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy.ndimage import map_coordinates

ASSETS = Path(__file__).resolve().parents[1] / "assets"
POSES = 25


def sample(image, x, y):
    return np.stack([map_coordinates(channel, (y, x), order=1, mode="nearest")
                     for channel in image.transpose(2, 0, 1)], axis=-1)


def smooth(low, high, value):
    t = np.clip((value-low)/(high-low), 0, 1)
    return t*t*(3-2*t)


def build():
    original = np.array(Image.open(ASSETS/"rama-archer.webp").convert("RGB"), dtype=float)
    height, width = original.shape[:2]
    y, x = np.mgrid[:height, :width].astype(float)
    # Separate the fine painted lines. Interpolate across the ink to restore the
    # narrow area of sky, cheek and costume that becomes visible during movement.
    nock_x, nock_y = 249, 168
    top = y < nock_y
    string_x = np.interp(y,[67,92,120,145,168,200,251,297,323],
                         [448,401.5,348,300.5,250,290,357,419,453])
    string_distance = np.abs(x-string_x)/np.sqrt(1+np.gradient(string_x,axis=0)**2)
    string = (y>67) & (y<323)
    line_y = 168+(x-249)*14/308
    shaft = (np.abs(y-line_y)<3) & (x>=249) & (x<=321)
    head = (x>=519) & (x<=566) & (abs(y-181)<13)
    def pigment(base, background, region):
        # Estimate coverage of antialiased ink against its local background.
        delta = np.abs(base-background).max(axis=2)
        alpha = np.where(region, smooth(4, 72, delta), 0)[..., None]
        return base*(1-alpha)+background*alpha, alpha
    shaft_bg = (sample(original,x,line_y-4.5)+sample(original,x,line_y+4.5))/2
    # The entire tip sits against blue sky.
    shaft_bg[head] = original[163,546]
    clean_arrow, arrow_alpha = pigment(original,shaft_bg,shaft|head)
    # Remove both the ink and its antialiased fringe before repainting the
    # flexing line. In the sky the two samples are the same background colour.
    string_bg = (sample(clean_arrow,string_x-6,y)+sample(clean_arrow,string_x+6,y))/2
    erase_string = (string*(1-smooth(1.3,2.9,string_distance)))[...,None]
    clean = clean_arrow*(1-erase_string)+string_bg*erase_string
    string_ink = (string*(1-smooth(.35,1.15,string_distance)))[...,None]

    # Elastic inverse mesh on the bent arm. Displacement falls to zero at the
    # shoulder; the head, bow grip, lower torso and costume stay on the base plate.
    arm_axis = 157 + .105*(x-80)
    upper_edge = smooth(-29,-11,y-arm_axis)
    lower_edge = 1-smooth(14,33,y-arm_axis)
    arm = upper_edge*lower_edge*(1-smooth(0,1,(151-y)/7)*smooth(112,135,x))*smooth(42,74,x)*(1-smooth(246,270,x))
    # The gold necklace starts immediately below the wrist. Anchor it before
    # filtering the half-size overlay to prevent colour bleeding across its rim.
    arm *= 1-smooth(187,199,y)*smooth(177,198,x)
    hand = smooth(88,232,x)
    arm_dx = arm*(10+14*hand)
    arm_dy = arm*(2.6-.9*hand)
    # Taper string displacement to zero at its two fixed endpoints.
    tension = np.where(top,(y-67)/101,(323-y)/155).clip(0,1)
    poses = []
    for phase in np.linspace(0,1,POSES):
        # Invert the source displacement so the wrist and the nock share the same destination.
        sx, sy = x.copy(), y.copy()
        for _ in range(4):
            sx, sy = (x+phase*map_coordinates(arm_dx,(sy,sx),order=1),
                      y+phase*map_coordinates(arm_dy,(sy,sx),order=1))
        pose = sample(clean,sx,sy)
        # Premultiplied layers retain the painting's irregular line and highlights.
        for paint, alpha, dx, dy in (
            (np.broadcast_to([221.,157.,74.],original.shape),string_ink,24*tension,1.7*tension),
            (original,arrow_alpha,24*((1-smooth(266,320,x))+smooth(490,516,x)),1.1*((1-smooth(266,320,x))+smooth(490,516,x))),
        ):
            px, py = x+phase*dx, y+phase*dy
            coverage = sample(alpha,px,py)
            pose = pose*(1-coverage)+sample(paint*alpha,px,py)
        # Ease into the retouched plate from the exact original at rest.
        # Outside the local edits the sampled RGB already equals the original.
        pose = original+(pose-original)*smooth(0,.22,phase)
        # Leave the forehead, eye and upper cheek on the untouched portrait.
        face_guard = (1-smooth(138,148,y))*(1-smooth(292,302,x))*smooth(232,242,x)
        pose += (original-pose)*face_guard[...,None]
        poses.append(pose.clip(0,255).round().astype('uint8'))
    # Store only changed pixels around the pose, including newly revealed sky.
    neutral = poses[0].astype('int16')
    cell = (width//2,height//2)
    book = Image.new('RGBA',(cell[0],cell[1]*POSES))
    for i, pose in enumerate(poses):
        delta = pose.astype('int16')-neutral
        ink = Image.fromarray((original+delta).clip(0,255).astype('uint8'))
        mask = Image.fromarray(np.any(delta!=0,axis=2).astype('uint8')*255)
        # A tiny collar keeps filtered edges continuous when downsampled in the browser.
        ink.putalpha(mask.filter(ImageFilter.MaxFilter(3)))
        book.paste(ink.resize(cell,Image.Resampling.LANCZOS),(0,i*cell[1]))
    book.save(ASSETS/'rama-draw.webp',quality=86,method=6)


if __name__ == '__main__':
    build()

"""Measure contact and travel in the actual composited artwork at every pose."""
from pathlib import Path
import unittest

from PIL import Image

ASSETS = Path(__file__).resolve().parents[1] / "assets"


class DrawArtwork(unittest.TestCase):
    def test_hand_and_ink_travel_together(self):
        with Image.open(ASSETS/"rama-draw.webp") as atlas, Image.open(ASSETS/"rama-archer.webp") as source:
            width, cell_height = atlas.width, atlas.width*source.height//source.width
            self.assertEqual(atlas.height, 25*cell_height)
            rest = source.convert("RGBA").resize((width,cell_height), Image.Resampling.LANCZOS)
            ends = []
            for i in range(25):
                with self.subTest(pose=i):
                    layer = atlas.crop((0,i*cell_height,width,(i+1)*cell_height))
                    if i == 0:
                        self.assertIsNone(layer.getchannel("A").getbbox())
                    pose = Image.alpha_composite(rest,layer).convert("RGB")
                    nose = max(x for y in range(86,95) for x in range(248,285)
                               if self.is_gold(pose.getpixel((x,y))))
                    ends.append(nose)
                    # Both the turquoise drawing hand and the ochre nock must
                    # occupy a small neighbourhood of their common moving joint.
                    x = round((249-i)/2)
                    y = round((168-1.7*i/24)/2)
                    joint = [pose.getpixel((u,v)) for u in range(x-3,x+4) for v in range(y-3,y+4)]
                    self.assertGreater(sum(g>r+10 and g>b for r,g,b in joint),20)
                    self.assertTrue(any(r>g+10 and r>b+40 for r,g,b in joint))
                    self.assertLessEqual(abs(nose-ends[0]+i/2),2)
            self.assertGreaterEqual(ends[0]-ends[-1],11)
            self.assertTrue(all(abs(a-b)<=2 for a,b in zip(ends,ends[1:])))

    @staticmethod
    def is_gold(pixel):
        red, green, blue = pixel
        return red>190 and green>115 and blue<105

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
            rest = Image.alpha_composite(Image.new("RGBA",rest.size,"#003145"),rest)
            ends = []
            for i in range(25):
                with self.subTest(pose=i):
                    layer = atlas.crop((0,i*cell_height,width,(i+1)*cell_height))
                    if i == 0:
                        self.assertIsNone(layer.getchannel("A").getbbox())
                    pose = Image.alpha_composite(rest,layer).convert("RGB")
                    nose = max(x for y in range(84,88) for x in range(248,285)
                               if self.is_gold(pose.getpixel((x,y))))
                    ends.append(nose)
                    # Both the shaded drawing fingers and the ochre nock must
                    # occupy a small neighbourhood of their common moving joint.
                    x = round((245-i)/2)
                    y = round((175-1.6*i/24)/2)
                    joint = [pose.getpixel((u,v)) for u in range(x-8,x+3) for v in range(y-3,y+5)]
                    self.assertGreater(sum(g>=r-18 and g>b and g>42 for r,g,b in joint),20)
                    self.assertTrue(any(r>g+10 and r>b+40 for r,g,b in joint))
                    self.assertLessEqual(abs(nose-ends[0]+i/2),2)
            self.assertGreaterEqual(ends[0]-ends[-1],11)
            self.assertTrue(all(abs(a-b)<=2 for a,b in zip(ends,ends[1:])))

    @staticmethod
    def is_gold(pixel):
        red, green, blue = pixel
        return red>55 and green>62 and red>blue+4

import base64
import struct
import unittest

from bewowed.fixtures import rooms


class FixtureTests(unittest.TestCase):
    def test_twelve_rooms_have_three_decodable_calibrated_png_views(self):
        first = list(rooms())
        second = list(rooms())
        self.assertEqual(len(first), 12)
        self.assertEqual(first, second)
        for views, objects in first:
            self.assertEqual(len(views), 3)
            for view in views:
                image = base64.b64decode(view["png"], validate=True)
                self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(struct.unpack(">II", image[16:24]), (256, 192))
                camera = view["camera"]
                self.assertEqual(camera["projection"], "orthographic")
                self.assertEqual((camera["width"], camera["height"]), (256, 192))
                self.assertEqual(len(camera["camera_to_world"]), 16)
            for obj in objects:
                self.assertEqual(set(obj), {"label", "center", "size"})
                self.assertEqual(len(obj["center"]), 3)
                self.assertEqual(len(obj["size"]), 3)
                self.assertTrue(all(value > 0 for value in obj["size"]))

    def test_duplicate_chair_golden_room(self):
        views, objects = list(rooms())[1]
        self.assertEqual([obj["label"] for obj in objects], ["chair", "chair", "table"])
        self.assertEqual(objects[0], {"label": "chair", "center": [0.0, 0.0, 0.45],
                                      "size": [0.5, 0.5, 0.9]})
        self.assertEqual(objects[1], {"label": "chair", "center": [2.0, 0.0, 0.45],
                                      "size": [0.5, 0.5, 0.9]})
        self.assertEqual(objects[2], {"label": "table", "center": [1.0, 1.0, 0.4],
                                      "size": [1.2, 0.8, 0.8]})
        self.assertEqual(len(views), 3)

    def test_first_room_is_empty(self):
        _, objects = list(rooms())[0]
        self.assertEqual(objects, [])


if __name__ == "__main__":
    unittest.main()

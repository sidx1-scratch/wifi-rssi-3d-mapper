"""Every view in the Android layout must declare its size.

The Android build does not check this: AAPT2 compiles the XML and Lint has no
rule for it, so a view that forgets layout_width only fails at runtime, when
LayoutInflater throws "You must supply a layout_width attribute" and the app
crashes on the first screen. That is exactly how the chips in activity_main
once shipped broken.
"""

import glob
import os
import unittest
import xml.etree.ElementTree as ET

ANDROID = "{http://schemas.android.com/apk/res/android}"
LAYOUTS = os.path.join(
    os.path.dirname(__file__), "..", "android_tracker", "app", "src", "main", "res", "layout"
)
# Elements that are not views and so take no size of their own.
NOT_VIEWS = {"merge", "include", "requestFocus", "tag"}


class LayoutSizeTest(unittest.TestCase):
    def test_every_child_declares_width_and_height(self):
        layouts = sorted(glob.glob(os.path.join(LAYOUTS, "*.xml")))
        self.assertTrue(layouts, "no Android layouts found")

        for path in layouts:
            root = ET.parse(path).getroot()
            missing = []

            def walk(element, parent):
                name = element.tag.split(".")[-1]
                if parent is not None and name not in NOT_VIEWS:
                    for attr in ("layout_width", "layout_height"):
                        if element.get(ANDROID + attr) is None:
                            missing.append(
                                "%s (id=%s) is missing %s"
                                % (name, element.get(ANDROID + "id", "none"), attr)
                            )
                for child in element:
                    walk(child, name)

            walk(root, None)
            with self.subTest(layout=os.path.basename(path)):
                self.assertEqual(missing, [], "\n".join(missing))


if __name__ == "__main__":
    unittest.main()

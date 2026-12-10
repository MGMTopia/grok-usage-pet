from unittest import TestCase, mock

import window_geometry as layout


class WindowGeometryTests(TestCase):
    def test_fits_tiny_and_portrait_work_areas_with_taskbar_insets(self):
        for area in (
            layout.WorkArea(0, 0, 320, 216),
            layout.WorkArea(40, 0, 375, 800),
            layout.WorkArea(0, 32, 1366, 768),
            layout.WorkArea(0, 0, 3400, 1440),
        ):
            with self.subTest(area=area):
                w, h, x, y = area.fit(area.right - 1, area.bottom - 1, 500, 560)
                self.assertEqual((w, h), (min(500, area.width), min(560, area.height)))
                self.assertEqual((x + w, y + h), (area.right, area.bottom))

    def test_negative_virtual_coordinates_stay_absolute_for_tk(self):
        area = layout.WorkArea(-1920, -1040, 0, 0)
        geometry = area.fit(-51, -550, 520, 300)
        self.assertEqual(geometry, (520, 300, -520, -550))
        self.assertEqual(layout.geometry(*geometry), "520x300+-520+-550")

    def test_oversized_pet_keeps_the_top_of_the_panel_visible(self):
        area = layout.WorkArea(-400, 0, 0, 260)
        self.assertEqual(area.position(-200, -50, 320, 540), (-320, 0))

    def test_windows_work_area_is_preferred_and_unsupported_platform_uses_tk(self):
        widget = mock.Mock()
        widget.winfo_screenwidth.return_value = 1536
        widget.winfo_screenheight.return_value = 864
        area = layout.WorkArea(-640, 36, 0, 480)
        with mock.patch.object(layout.sys, "platform", "win32"), mock.patch.object(
            layout, "_windows_work_area", return_value=area
        ) as native:
            self.assertEqual(layout.work_area(widget, -120, 92), area)
            native.assert_called_once_with(-120, 92)
        with mock.patch.object(layout.sys, "platform", "darwin"):
            self.assertEqual(layout.work_area(widget, 0, 0), layout.WorkArea(0, 0, 1536, 864))

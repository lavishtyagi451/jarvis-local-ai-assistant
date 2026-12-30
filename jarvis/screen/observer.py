"""Screen observation using Windows UI Automation with in-memory OCR fallback."""

from __future__ import annotations

import logging
import shutil
import time
from typing import Protocol

from jarvis.screen.models import BoundingBox, ScreenObservation, UIElement

logger = logging.getLogger("jarvis.screen.observer")

_CONTROL_TYPE_MAP = {
    "ButtonControl": "button",
    "HyperlinkControl": "link",
    "EditControl": "edit",
    "DocumentControl": "edit",
    "ComboBoxControl": "combobox",
    "MenuItemControl": "menu",
    "TabItemControl": "tab",
    "ListItemControl": "list_item",
    "TextControl": "text",
    "CheckBoxControl": "checkbox",
    "RadioButtonControl": "radio",
}


class ScreenObserver(Protocol):
    """Protocol for capturing structured desktop UI observations."""

    def observe(self, use_ocr_fallback: bool = True) -> ScreenObservation: ...


def _get_dpi_scale() -> float:
    try:
        import ctypes

        user32 = ctypes.windll.user32
        dpi = user32.GetDpiForSystem()
        return round(float(dpi) / 96.0, 2) if dpi else 1.0
    except Exception:
        return 1.0


def _enable_dpi_awareness() -> None:
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class WindowsScreenObserver:
    """Observes the active Windows desktop window via UI Automation and optional OCR."""

    def __init__(self, max_elements: int = 120, max_depth: int = 10) -> None:
        self.max_elements = max_elements
        self.max_depth = max_depth
        _enable_dpi_awareness()
        self._tesseract_available = shutil.which("tesseract") is not None

    def _observe_uia(self) -> tuple[str, int, list[UIElement]]:
        elements: list[UIElement] = []
        title = ""
        hwnd = 0

        try:
            import pythoncom

            pythoncom.CoInitialize()
        except Exception:
            pass

        try:
            import uiautomation as auto

            window = auto.GetForegroundControl()
            if window is None:
                return "", 0, []

            title = str(window.Name or "").strip()
            hwnd = int(window.NativeWindowHandle or 0)

            queue: list[tuple[object, int]] = [(window, 0)]
            seen = 0
            while queue and len(elements) < self.max_elements and seen < 600:
                ctrl, depth = queue.pop(0)
                seen += 1
                if depth > 0:
                    try:
                        ctype = str(getattr(ctrl, "ControlTypeName", "") or "")
                        mapped_type = _CONTROL_TYPE_MAP.get(ctype)
                        if mapped_type:
                            rect = ctrl.BoundingRectangle
                            bbox = BoundingBox(int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
                            if bbox.is_valid:
                                name = str(getattr(ctrl, "Name", "") or "").strip()
                                is_editable = mapped_type in {"edit", "combobox"}
                                value = ""
                                if is_editable:
                                    try:
                                        vp = ctrl.GetValuePattern()
                                        if vp is not None:
                                            value = str(vp.Value or "").strip()
                                    except Exception:
                                        value = ""
                                lower_name = name.lower()
                                if is_editable and ("search" in lower_name or "address" in lower_name or "query" in lower_name):
                                    mapped_type = "search"
                                if name or is_editable:
                                    is_focused = False
                                    try:
                                        is_focused = bool(ctrl.HasKeyboardFocus)
                                    except Exception:
                                        pass
                                    is_enabled = True
                                    try:
                                        is_enabled = bool(ctrl.IsEnabled)
                                    except Exception:
                                        pass
                                    elements.append(
                                        UIElement(
                                            element_id=f"el_{len(elements) + 1}",
                                            element_type=mapped_type,
                                            text=name,
                                            bbox=bbox,
                                            source="uia",
                                            confidence=0.95,
                                            window_title=title,
                                            window_hwnd=hwnd,
                                            is_enabled=is_enabled,
                                            is_focused=is_focused,
                                            is_editable=is_editable,
                                            value=value,
                                            control_ref=ctrl,
                                        )
                                    )
                    except Exception:
                        pass

                if depth < self.max_depth:
                    try:
                        for child in ctrl.GetChildren():
                            queue.append((child, depth + 1))
                    except Exception:
                        pass
        except ImportError:
            logger.debug("uiautomation not installed; skipping UIA inspection.")
        except Exception as exc:
            logger.debug("UIA observation error: %s", exc)

        return title, hwnd, elements

    def _observe_ocr(self, title: str, hwnd: int, start_index: int) -> list[UIElement]:
        """In-memory screen capture + Tesseract OCR fallback (never saves screenshots)."""
        if not self._tesseract_available:
            return []
        try:
            import mss
            import pytesseract
            from PIL import Image
        except ImportError:
            return []

        ocr_elements: list[UIElement] = []
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                shot = sct.grab(monitor)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                offset_x = int(monitor.get("left", 0))
                offset_y = int(monitor.get("top", 0))

            data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            count = len(data.get("text", []))
            for i in range(count):
                word = str(data["text"][i] or "").strip()
                conf_raw = data["conf"][i]
                try:
                    conf = float(conf_raw)
                except (TypeError, ValueError):
                    conf = -1.0
                if not word or conf < 60.0:
                    continue
                left = offset_x + int(data["left"][i])
                top = offset_y + int(data["top"][i])
                width = int(data["width"][i])
                height = int(data["height"][i])
                bbox = BoundingBox(left, top, left + width, top + height)
                if not bbox.is_valid:
                    continue
                ocr_elements.append(
                    UIElement(
                        element_id=f"ocr_{start_index + len(ocr_elements) + 1}",
                        element_type="text",
                        text=word,
                        bbox=bbox,
                        source="ocr",
                        confidence=round(conf / 100.0, 2),
                        window_title=title,
                        window_hwnd=hwnd,
                    )
                )
                if len(ocr_elements) >= 60:
                    break
        except Exception as exc:
            logger.debug("OCR fallback failed: %s", exc)
        return ocr_elements

    def _screen_size(self) -> tuple[int, int]:
        try:
            import mss

            with mss.mss() as sct:
                mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                return int(mon.get("width", 0)), int(mon.get("height", 0))
        except Exception:
            return 0, 0

    def observe(self, use_ocr_fallback: bool = True) -> ScreenObservation:
        title, hwnd, elements = self._observe_uia()
        sources: list[str] = ["uia"] if elements else []
        notes = ""

        if use_ocr_fallback and len(elements) < 5:
            ocr_elems = self._observe_ocr(title, hwnd, start_index=len(elements))
            if ocr_elems:
                elements.extend(ocr_elems)
                sources.append("ocr")
            elif not elements and not self._tesseract_available:
                notes = "Accessibility tree returned limited elements and Tesseract OCR is not installed."

        width, height = self._screen_size()
        return ScreenObservation(
            window_title=title,
            window_hwnd=hwnd,
            elements=elements,
            timestamp=time.monotonic(),
            screen_width=width,
            screen_height=height,
            dpi_scale=_get_dpi_scale(),
            sources_used=tuple(sources),
            notes=notes,
        )

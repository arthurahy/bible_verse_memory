import json
import os
import sys
from pathlib import Path
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.app import App
from kivy.clock import Clock
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.properties import (
    BooleanProperty,
    DictProperty,
    ListProperty,
    NumericProperty,
    StringProperty,
)
from kivy.storage.jsonstore import JsonStore
from kivy.uix.button import Button
from kivy.uix.screenmanager import ScreenManager, Screen
from pathlib import Path
from kivy.uix.popup import Popup
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.metrics import dp

BASE = Path(__file__).resolve().parent
DATA_FILE = BASE / "data" / "catalog_tb.json"


class MainScreen(Screen):
    pass

class ProgramScreen(Screen):
    pass

class AboutScreen(Screen):
    pass

class BookmarksScreen(Screen):
    bookmarks = ListProperty([])

    def on_pre_enter(self):
        self.refresh()

    def refresh(self):
        app = App.get_running_app()
        self.bookmarks = app.get_bookmark_entries()

        box = self.ids.bookmark_list
        box.clear_widgets()

        if not self.bookmarks:
            box.add_widget(Factory.BigListButton(text="(No bookmarks yet)"))
            return

        for bm in self.bookmarks:
            title = bm.get("title", bm["item_id"])
            btn = Factory.BigListButton(text=title)
            pid, sid, idx = bm["program_id"], bm["subtopic_id"], bm["index"]
            btn.bind(on_release=lambda _btn, pid=pid, sid=sid, idx=idx: app.open_detail(pid, sid, idx))
            box.add_widget(btn)


class SubtopicScreen(Screen):
    program_id = StringProperty("")
    program_title = StringProperty("")
    subtopics = ListProperty([])

    def load_program(self, program_id: str) -> bool:
        app = App.get_running_app()
        programs = app.catalog.get("programs", [])

        pid = str(program_id).strip().casefold()
        prog = next((p for p in programs if str(p.get("program_id","")).strip().casefold() == pid), None)
        if not prog:
            return False

        self.program_id = prog.get("program_id", "")
        self.program_title = prog.get("program_title", self.program_id)
        self.subtopics = prog.get("subtopics", [])

        box = self.ids.subtopic_list
        box.clear_widgets()
        for sub in self.subtopics:
            btn = Factory.BigListButton(text=sub.get("subtopic_title", ""))
            sid = sub.get("subtopic_id", "")
            btn.bind(on_release=lambda _btn, sid=sid: app.open_items(self.program_id, sid))
            box.add_widget(btn)

        return True


class ItemListScreen(Screen):
    program_id = StringProperty("")
    subtopic_id = StringProperty("")
    subtopic_title = StringProperty("")
    items = ListProperty([])

    def load_subtopic(self, program_id: str, subtopic_id: str):
        app = App.get_running_app()
        prog = next((p for p in app.catalog["programs"] if p["program_id"] == program_id), None)
        if not prog:
            return

        sub = next((s for s in prog["subtopics"] if s["subtopic_id"] == subtopic_id), None)
        if not sub:
            return

        self.program_id = program_id
        self.subtopic_id = subtopic_id
        self.subtopic_title = sub["subtopic_title"]
        self.items = sub["items"]

        box = self.ids.item_list
        box.clear_widgets()

        for idx, it in enumerate(self.items):
            btn = Factory.BigListButton(text=it["title"])
            btn.bind(on_release=lambda _btn, i=idx: app.open_detail(self.program_id, self.subtopic_id, i))
            box.add_widget(btn)


class VerseCard(Screen):
    item = DictProperty({})


class DetailScreen(Screen):
    """
    Lazy 3-card Carousel (prev/current/next), BUT LIMITED to one subtopic.
    Stops at boundaries (no wrap-around, no crossing subtopic).
    """
    program_id = StringProperty("")
    subtopic_id = StringProperty("")
    subtopic_title = StringProperty("")

    items = ListProperty([])     # items ONLY for current subtopic
    index = NumericProperty(0)   # local index inside the subtopic
    building = BooleanProperty(False)

    _center_slot = 1
    _resetting = BooleanProperty(False)

    def _clamp_index(self, i: int) -> int:
        if not self.items:
            return 0
        return max(0, min(int(i), len(self.items) - 1))

    def _get_item(self, i: int) -> dict:
        return self.items[self._clamp_index(i)]

    def _build_window(self):
        """
        Build 1..3 VerseCards depending on boundary:
        - at first item: show [current, next] (2 cards) and lock prev
        - at last item: show [prev, current] (2 cards) and lock next
        - middle: show [prev, current, next] (3 cards)
        Carousel index is set to point at the current card.
        """
        carousel = self.ids.get("carousel")
        if not carousel:
            return

        n = len(self.items)
        if n == 0:
            carousel.clear_widgets()
            return

        i = int(self.index)
        i = self._clamp_index(i)
        self.index = i

        carousel.clear_widgets()

        # Determine which cards to show
        if n == 1:
            # only one verse
            carousel.add_widget(VerseCard(item=self._get_item(i)))
            target_slot = 0
        elif i == 0:
            # first verse: current + next
            carousel.add_widget(VerseCard(item=self._get_item(i)))       # slot 0
            carousel.add_widget(VerseCard(item=self._get_item(i + 1)))   # slot 1
            target_slot = 0
        elif i == n - 1:
            # last verse: prev + current
            carousel.add_widget(VerseCard(item=self._get_item(i - 1)))   # slot 0
            carousel.add_widget(VerseCard(item=self._get_item(i)))       # slot 1
            target_slot = 1
        else:
            # middle: prev + current + next
            carousel.add_widget(VerseCard(item=self._get_item(i - 1)))   # slot 0
            carousel.add_widget(VerseCard(item=self._get_item(i)))       # slot 1
            carousel.add_widget(VerseCard(item=self._get_item(i + 1)))   # slot 2
            target_slot = 1

        # Snap carousel to the current verse slot
        self._resetting = True
        carousel.index = target_slot
        self._resetting = False

        self._update_nav_buttons()

    def _update_nav_buttons(self):
        # Optional: disable prev/next buttons at boundaries
        prev_btn = self.ids.get("prev_btn")
        next_btn = self.ids.get("next_btn")
        if prev_btn:
            prev_btn.disabled = (len(self.items) <= 1) or (int(self.index) <= 0)
        if next_btn:
            next_btn.disabled = (len(self.items) <= 1) or (int(self.index) >= len(self.items) - 1)

    def _refresh_star_and_last(self):
        app = App.get_running_app()
        app.save_last(self.program_id, self.subtopic_id, int(self.index))
        self.update_star()

    def open(self, program_id: str, subtopic_id: str, index: int):
        """
        Open Detail limited to a single subtopic.
        """
        app = App.get_running_app()

        prog = next((p for p in app.catalog["programs"] if p["program_id"] == program_id), None)
        if not prog:
            return

        sub = next((s for s in prog.get("subtopics", []) if s.get("subtopic_id") == subtopic_id), None)
        if not sub:
            return

        self.program_id = program_id
        self.subtopic_id = subtopic_id
        self.subtopic_title = sub.get("subtopic_title", "")

        self.items = sub.get("items", [])
        if not self.items:
            return

        self.index = self._clamp_index(index)

        self.building = True
        carousel = self.ids.get("carousel")
        if not carousel:
            Clock.schedule_once(lambda _dt: self.open(program_id, subtopic_id, index), 0)
            return

        self._build_window()
        self.building = False
        self._refresh_star_and_last()

    def on_carousel_index(self, idx):
        """
        Carousel index change means user swiped.
        But since we may have 2 cards at boundaries, map carefully:
        - middle (3 cards): idx==0 -> prev, idx==2 -> next
        - first (2 cards current+next): idx==1 -> next
        - last  (2 cards prev+current): idx==0 -> prev
        """
        if self.building or self._resetting or idx is None or not self.items:
            return

        idx = int(idx)
        n = len(self.items)
        i = int(self.index)

        if n <= 1:
            return

        if i == 0:
            # we show [current(slot0), next(slot1)]
            if idx == 1:
                self.index = 1
            else:
                return
        elif i == n - 1:
            # we show [prev(slot0), current(slot1)]
            if idx == 0:
                self.index = n - 2
            else:
                return
        else:
            # we show [prev(0), current(1), next(2)]
            if idx == 0:
                self.index = i - 1
            elif idx == 2:
                self.index = i + 1
            else:
                return

        self.building = True
        self._build_window()
        self.building = False
        self._refresh_star_and_last()

    def prev(self):
        if int(self.index) <= 0:
            return
        self.index = int(self.index) - 1
        self.building = True
        self._build_window()
        self.building = False
        self._refresh_star_and_last()

    def next(self):
        if int(self.index) >= len(self.items) - 1:
            return
        self.index = int(self.index) + 1
        self.building = True
        self._build_window()
        self.building = False
        self._refresh_star_and_last()

    def current_item_id(self) -> str:
        if not self.items:
            return ""
        return self._get_item(int(self.index)).get("item_id", "")

    def update_star(self):
        app = App.get_running_app()
        star = self.ids.get("star_btn")
        if not star:
            return
        star.text = "★" if app.is_bookmarked(self.current_item_id()) else "☆"

    def toggle_star(self):
        app = App.get_running_app()
        item_id = self.current_item_id()
        if not item_id:
            return
        app.toggle_bookmark_item(item_id)
        self.update_star()



class BibleVerseMemoryApp(App):
    catalog = DictProperty({})
    text_scale = NumericProperty(1.0)

    def _store_path(self) -> str:
        """
        Desktop (Linux/Windows/macOS): store settings in ./data/settings.json (project folder)
        Android: store settings in app user_data_dir (writable on device)
        """
        # Android detection (works on buildozer/python-for-android)
        if hasattr(sys, "getandroidapilevel"):
            p = Path(self.user_data_dir)
            p.mkdir(parents=True, exist_ok=True)
            return str(p / "settings.json")

        # Desktop dev: keep settings in project folder
        p = BASE / "data"
        p.mkdir(parents=True, exist_ok=True)
        return str(p / "settings.json")

    def open_about(self):
        self.push_screen("about")

    def load_ui_settings(self):
        # create store in writable location
        self.store = JsonStore(self._store_path())

        # load saved font scale (if exists)
        if self.store.exists("ui"):
            ui = self.store.get("ui")
            self.text_scale = float(ui.get("text_scale", 1.0))

    def save_ui_settings(self):
        if not hasattr(self, "store") or self.store is None:
            self.store = JsonStore(self._store_path())
        self.store.put("ui", text_scale=float(self.text_scale))

    # ---------- Bookmarks store helpers ----------
    def _load_bookmark_ids(self) -> list[str]:
        if not self.store.exists("bookmarks"):
            return []
        data = self.store.get("bookmarks")
        ids = data.get("item_ids", [])
        return [str(x) for x in ids]

    def _save_bookmark_ids(self, item_ids: list[str]):
        seen = set()
        clean = []
        for x in item_ids:
            if x not in seen:
                seen.add(x)
                clean.append(x)
        self.store.put("bookmarks", item_ids=clean)

    def clear_all_bookmarks(self):
        self._save_bookmark_ids([])

    def is_bookmarked(self, item_id: str) -> bool:
        return item_id in set(self._load_bookmark_ids())

    def toggle_bookmark_item(self, item_id: str):
        ids = self._load_bookmark_ids()
        if item_id in ids:
            ids = [x for x in ids if x != item_id]
        else:
            ids.append(item_id)
        self._save_bookmark_ids(ids)

    def get_bookmark_entries(self) -> list[dict]:
        ids = self._load_bookmark_ids()
        if not ids:
            return []

        found = []
        wanted = set(ids)

        for prog in self.catalog.get("programs", []):
            pid = prog["program_id"]
            for sub in prog.get("subtopics", []):
                sid = sub["subtopic_id"]
                for idx, it in enumerate(sub.get("items", [])):
                    if it["item_id"] in wanted:
                        found.append(
                            {
                                "item_id": it["item_id"],
                                "title": it.get("title", it["item_id"]),
                                "program_id": pid,
                                "subtopic_id": sid,
                                "index": idx,
                            }
                        )

        order = {item_id: i for i, item_id in enumerate(ids)}
        found.sort(key=lambda x: order.get(x["item_id"], 10**9))
        return found

    # ---------- Contact helpers ----------
    def copy_email(self):
        email = "paranavigatorsalatiga@gmail.com"   # ganti dengan email asli
        Clipboard.copy(email)

    def copy_wa(self):
        wa = "+6281393691270"   # ganti dengan nomor WA asli
        Clipboard.copy(wa)

    def close_app(self):
        self.stop()
    
    def confirm_exit(self):
        # Popup content
        root_box = BoxLayout(orientation="vertical", spacing=dp(12), padding=dp(12))

        msg = Label(
            text="Exit the app?",
            halign="center",
            valign="middle",
            text_size=(dp(260), None),
        )
        root_box.add_widget(msg)

        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))

        btn_cancel = Button(text="Cancel")
        btn_exit = Button(text="Exit")

        btn_row.add_widget(btn_cancel)
        btn_row.add_widget(btn_exit)
        root_box.add_widget(btn_row)

        popup = Popup(
            title="Confirm",
            content=root_box,
            size_hint=(None, None),
            size=(dp(300), dp(200)),
            auto_dismiss=False,
        )

        btn_cancel.bind(on_release=lambda *_: popup.dismiss())
        btn_exit.bind(on_release=lambda *_: (popup.dismiss(), self.close_app()))

        popup.open()

    # ---------- Navigation ----------
    def push_screen(self, name: str):
        if not hasattr(self, "nav_stack"):
            self.nav_stack = []
        current = self.root.current
        if current != name:
            if not self.nav_stack or self.nav_stack[-1] != current:
                self.nav_stack.append(current)
        self.root.current = name

    def go_back(self):
        if not hasattr(self, "nav_stack") or not self.nav_stack:
            return
        self.root.current = self.nav_stack.pop()

    def show_menu(self):
        Factory.MenuDrawer().open()

    def open_bookmarks(self):
        self.push_screen("bookmarks")

    def open_subtopics(self, program_id: str):
        ok = self.root.get_screen("subtopics").load_program(program_id)
        if ok:
            self.push_screen("subtopics")
        else:
            # optional: push anyway but show "not found" screen, or toast
            self.push_screen("subtopics")
            self.root.get_screen("subtopics").program_title = f"Program not found: {program_id}"

    def open_items(self, program_id: str, subtopic_id: str):
        self.root.get_screen("items").load_subtopic(program_id, subtopic_id)
        self.push_screen("items")

    def open_detail(self, program_id: str, subtopic_id: str, index: int):
        self.root.get_screen("detail").open(program_id, subtopic_id, index)
        self.push_screen("detail")

    def open_detail_program(self, program_id: str, flat_index: int = 0):
        self.root.get_screen("detail").open_program(program_id, flat_index)
        self.push_screen("detail")

    def _on_keyboard(self, window, key, scancode, codepoint, modifiers):
        # Android back button / Escape key
        if key == 27:
            if self.root.current != "main":
                self.go_back()
            else:
                self.confirm_exit()
            return True
        return False

    def on_start(self):
        Window.bind(on_keyboard=self._on_keyboard)

    def on_stop(self):
        Window.unbind(on_keyboard=self._on_keyboard)

    # ---------- Last position ----------
    def save_last(self, program_id: str, subtopic_id: str, index: int):
        self.store.put("last", program_id=program_id, subtopic_id=subtopic_id, index=int(index))

    def go_to_last(self):
        if not self.store.exists("last"):
            return
        last = self.store.get("last")
        self.open_detail(last["program_id"], last["subtopic_id"], last.get("index", 0))


    def build(self):
        # Load settings FIRST so KV can read app.text_scale immediately
        self.load_ui_settings()

        Builder.load_file(str(BASE / "app.kv"))

        if not DATA_FILE.exists():
            raise FileNotFoundError(f"Missing {DATA_FILE}. Run: python tools/build_catalog_tb.py")

        self.catalog = json.loads(DATA_FILE.read_text(encoding="utf-8"))

        sm = ScreenManager()
        sm.add_widget(MainScreen(name="main"))
        sm.add_widget(ProgramScreen(name="programs"))
        sm.add_widget(BookmarksScreen(name="bookmarks"))
        sm.add_widget(SubtopicScreen(name="subtopics"))
        sm.add_widget(ItemListScreen(name="items"))
        sm.add_widget(DetailScreen(name="detail"))
        sm.add_widget(AboutScreen(name="about"))
        return sm


if __name__ == "__main__":
    BibleVerseMemoryApp().run()

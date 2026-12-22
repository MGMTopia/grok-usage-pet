"""The pet's state and animation: mood, one-shot clips, pointer tracking, frame timing and the sprite.

Moved out of pet.py without behaviour changes. Each function takes the
running ``UsagePet`` as ``app``; helpers that still live in pet.py are
reached through ``_host(app)``, the module that defines the app's class
(``pet``, or ``__main__`` when pet.py is run directly), so tests that
patch ``pet.<name>`` keep working and there is no circular import.
"""

from __future__ import annotations

import sys
import tkinter as tk



def _host(app):
    return sys.modules[type(app).__module__]


def load_sprites(app) -> None:
    host = _host(app)
    if host.ImageTk is None:
        return
    cached = app._skin_frame_cache.get(app.skin_id)
    if cached is not None:
        anims, looks = cached
        app._anims = anims
        app._looks = looks
        return
    loaded = host.load_atlas_frames()
    app._looks = list(loaded.pop("_looks", []))
    app._anims = loaded
    if app._anims:
        app._skin_frame_cache[app.skin_id] = (app._anims, app._looks)
        return
    for key, name in (
        ("idle", "pet_idle.png"),
        ("happy", "pet_happy.png"),
        ("low", "pet_low.png"),
    ):
        photo = host.load_sprite(name, host.SPRITE_H)
        if photo is not None:
            app._photos[key] = photo



def mood(app) -> str:
    remaining = app._remainings()
    if not remaining:
        return "idle"
    worst = min(remaining)
    if worst < 20:
        return "low"
    if worst >= 55:
        return "happy"
    return "idle"



def note_activity(app) -> None:
    host = _host(app)
    app._last_activity = host.time.monotonic()



def maybe_idle_wave(app, now: float) -> None:
    host = _host(app)
    if app._drag or app._oneshot or app._closing:
        return
    if not host.idle_wave_due(app._last_activity, now):
        return
    app._play_oneshot("waving")
    app._last_activity = now



def play_oneshot(app, name: str, *, reverse: bool = False) -> None:
    if name not in app._anims:
        return
    app._oneshot = name
    app._reverse_oneshot = reverse
    if app._anim == name:
        app._frame = 0
        app._frame_acc = 0.0



def play_module_reaction(app, name: str) -> None:
    if app._drag or app._oneshot in {"waving", "jumping", "alarm"}:
        return
    app._play_oneshot(name)



def look_index(app) -> int | None:
    host = _host(app)
    if len(app._looks) < 16:
        return None
    try:
        px = app.root.winfo_pointerx()
        py = app.root.winfo_pointery()
        wx = app.root.winfo_rootx()
        wy = app.root.winfo_rooty()
    except tk.TclError:
        return None
    x0, y0, x1, y1 = app._sprite_box
    cx = wx + (x0 + x1) / 2
    cy = wy + (y0 + y1) / 2
    dx = px - cx
    dy = py - cy
    dist = host.math.hypot(dx, dy)
    active = app._anim in {"peek", "look"} and app._look_target is not None
    min_dist, max_dist = host.LOOK_STAY_DISTANCE if active else host.LOOK_ENTER_DISTANCE
    if dist < min_dist or dist > max_dist:
        return None
    ang = host.math.degrees(host.math.atan2(dx, -dy))
    if ang < 0:
        ang += 360
    if active:
        target_center = app._look_target * host.LOOK_STEP_DEGREES
        hold_angle = host.LOOK_STEP_DEGREES / 2 + host.LOOK_SECTOR_HYSTERESIS_DEGREES
        if host._angular_distance_degrees(ang, target_center) <= hold_angle:
            return app._look_target
    return int((ang + host.LOOK_STEP_DEGREES / 2) / host.LOOK_STEP_DEGREES) % host.LOOK_SECTORS



def current_anim(app) -> str:
    # Pointer interaction is an explicit user action. Keep it ahead of the
    # ambient waiting/running/review states; otherwise a fresh machine with
    # no snapshot yet, an in-flight refresh, or an open quota bubble can
    # calculate a look target but never display any of the 16 look frames.
    host = _host(app)
    previous = getattr(app, "_look_target", None)
    app._look_target = app._look_index()
    if "peek" in app._anims and not app._drag:
        directional = "_turns" in app._anims
        turn_back = app._look_target is None
        if directional and app._anim in ("peek", "look") and app._look_target is not None:
            # A large change should cross the front of the face. Following the
            # ring instead would send a horizontal glance over the ceiling.
            heading = app._look_frame if app._anim == "look" else getattr(app, "_peek_heading", None)
            if heading is None:
                heading = app._look_target
            depth = 7 if app._anim == "look" else (7 - app._frame if app._reverse_oneshot else app._frame)
            delta = (app._look_target - heading) % host.LOOK_SECTORS
            turn_back = depth > 2 and min(delta, host.LOOK_SECTORS - delta) >= 5
            if turn_back:
                app._peek_heading = heading
            elif depth <= 2:
                app._peek_heading = app._look_target
            else:
                app._peek_heading = host._step_circular_index(heading, app._look_target)
        elif app._look_target is not None:
            app._peek_heading = app._look_target
        elif app._anim == "look":
            app._peek_heading = getattr(app, "_look_frame", previous)
        if app._anim == "peek" and app._oneshot == "peek":
            # Turn around on the displayed frame, even on rapid re-entry.
            reverse = turn_back
            if reverse != app._reverse_oneshot:
                app._frame = len(app._anims["peek"]) - 1 - app._frame
                app._reverse_oneshot = reverse
        elif (app._oneshot is None and app._look_target is not None
              and (previous is None or (directional and app._anim == "settle"))):
            app._play_oneshot("peek")
        elif previous is not None and turn_back and app._anim in {"peek", "look"} and app._oneshot is None:
            app._play_oneshot("peek", reverse=True)
    resolved = host.resolve_animation_state(
        dragging=bool(app._drag),
        drag_dx=getattr(app, "_drag_dx", 0),
        oneshot=getattr(app, "_oneshot", None),
        look_target=app._look_target,
        snapshot_present=app.snap is not None,
        busy=getattr(app, "_busy", False),
        bars_visible=app.bars_visible(),
        animations=app._anims,
        quota_enabled=host.quota_sources_enabled(getattr(app, "enabled", host.DEFAULT_ENABLED)),
        current_animation=getattr(app, "_anim", "idle"),
    )
    if resolved is not None:
        return resolved
    return app.mood()



def current_photo(app):
    host = _host(app)
    if app._anim == "look":
        if app._look_frame is not None and len(app._looks) >= host.LOOK_SECTORS:
            return app._looks[app._look_frame % len(app._looks)]
    frames = app._anims.get(app._anim) or app._anims.get("idle") or []
    if frames:
        index = app._frame % len(frames)
        if app._anim == "settle":
            opening = app._anims.get("_settle_" + getattr(app, "_settle_direction", ""), ())
            if index < len(opening):
                return opening[index]
        if app._anim == "peek" and getattr(app, "_reverse_oneshot", False):
            index = len(frames) - 1 - index
        if app._anim == "peek" and "_turns" in app._anims:
            heading = getattr(app, "_peek_heading", None)
            if heading is not None:
                return app._anims["_turns"][heading][index]
        if app._anim == "peek" and "peek" in host.CLIP_TIMINGS and index >= len(frames) - 2:
            # Follow a side gaze through the existing three-quarter poses.
            # On exit, follow the same path back from the last visible angle.
            heading = getattr(app, "_peek_heading", None)
            if heading is not None and len(getattr(app, "_looks", ())) >= host.LOOK_SECTORS:
                angle = (heading + 8) % 16 - 8
                if 3 <= abs(angle) <= 5:
                    step = round(abs(angle) * (index - len(frames) + 3) / 3)
                    return app._looks[step if angle > 0 else -step]
        return frames[index]
    mood = app.mood()
    return app._photos.get(mood) or app._photos.get("idle")



def animate(app) -> None:
    pet_host = _host(app)
    app._tick += 1
    now = pet_host.time.monotonic()
    elapsed_ms = (now - app._last_anim_at) * 1000.0
    app._last_anim_at = now
    app._maybe_idle_wave(now)
    name = app._current_anim()
    frames = app._anims.get(name) or []
    if name != app._anim:
        app._anim = name
        app._frame = 0
        app._frame_acc = 0.0
        app._look_acc = 0.0
        if name == "look":
            app._look_frame = app._look_target
            if "_turns" in app._anims and getattr(app, "_peek_heading", None) is not None:
                app._look_frame = app._peek_heading
    else:
        if name == "look" and app._look_target is not None:
            if app._look_frame is None:
                app._look_frame = app._look_target
            steps, app._look_acc = pet_host._frame_clock_steps(
                app._look_acc,
                elapsed_ms,
                pet_host.LOOK_TRANSITION_MS,
            )
            for _ in range(min(steps, pet_host.LOOK_SECTORS)):
                if app._look_frame == app._look_target:
                    break
                app._look_frame = pet_host._step_circular_index(
                    app._look_frame,
                    app._look_target,
                )
        elif frames:
            timing = pet_host.CLIP_TIMINGS.get(name)
            if timing and len(timing) == len(frames) and app._oneshot == name:
                steps, app._frame_acc = pet_host._clip_steps(
                    app._frame_acc, elapsed_ms, timing, app._frame, app._reverse_oneshot)
            else:
                steps, app._frame_acc = pet_host._frame_clock_steps(
                    app._frame_acc, elapsed_ms, pet_host.ANIM_MS.get(name, 200))
            last = len(frames) - 1
            if steps and app._oneshot == name and name in pet_host.ONESHOT_ANIMS:
                next_frame = app._frame + steps
                if next_frame > last:
                    app._frame = last
                    app._frame_acc = 0.0
                    if app._oneshot == name:
                        app._oneshot = None
                else:
                    app._frame = next_frame
            elif steps:
                app._frame = (app._frame + steps) % len(frames)
    if getattr(app, "clock_enabled", {}).get("timer"):
        was_ringing = bool(pet_host.clock_module.normalize_clock_state(getattr(app, "clock_state", {})).get("timer_ringing"))
        app.clock_state = pet_host.clock_module.advance_timer(getattr(app, "clock_state", {}), pet_host.time.time())
        if app.clock_state.get("timer_ringing") and not was_ringing:
            app._raise_alarm()
            app.persist()
        elif app.clock_state.get("timer_ringing") and not app._drag:
            pulses = getattr(app, "_alarm_pulses", 0)
            if app._oneshot is None and pulses < (1 if "alarm" in app._anims else 4):
                app._play_alarm_pulse()
    app._draw_frame()
    app.root.after(pet_host.TICK_MS, app.animate)
    host = getattr(app, "_modules", None)
    interval = host.refresh_ms(app.enabled) if host is not None else (
        pet_host.REFRESH_MS if pet_host.quota_sources_enabled(app.enabled) else None
    )
    if interval and app._tick * pet_host.TICK_MS % interval < pet_host.TICK_MS:
        app.refresh_now()



def draw_sprite(app) -> None:
    host = _host(app)
    c = app.canvas
    sprite_y = app._sprite_y
    cx = app._win_w // 2
    photo = app._current_photo()
    item = getattr(app, "_sprite_item", None)
    if photo is not None:
        h = photo.height()
        w = photo.width()
        center = (cx, sprite_y + h // 2)
        if item is not None and c.type(item) == "image":
            if getattr(app, "_sprite_center", None) != center:
                c.coords(item, *center)
            if getattr(app, "_sprite_photo", None) is not photo:
                c.itemconfigure(item, image=photo)
        else:
            c.delete(host.SPRITE_TAG)
            item = c.create_image(*center, image=photo, tags=(host.SPRITE_TAG,))
            c.tag_lower(item)
        app._sprite_item, app._sprite_photo, app._sprite_center = item, photo, center
        app._sprite_box = (cx - w // 2, sprite_y, cx + w // 2, sprite_y + h)
        return
    c.delete(host.SPRITE_TAG)
    app._sprite_item = app._sprite_photo = app._sprite_center = None
    c.create_oval(
        cx - 48,
        sprite_y + 20,
        cx + 48,
        sprite_y + 120,
        fill="#f7f7f7",
        outline="#222",
        width=2,
        tags=(host.SPRITE_TAG,),
    )
    c.create_text(cx, sprite_y + 70, text=":)", font=("Segoe UI", 18, "bold"), tags=(host.SPRITE_TAG,))
    c.tag_lower(host.SPRITE_TAG)
    app._sprite_box = (cx - 48, sprite_y + 20, cx + 48, sprite_y + 120)

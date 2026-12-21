from datetime import datetime, time as wall_time, timedelta
from time import monotonic

from .calendar_renderer import render_calendar
from .mode import Mode
from settings import settings


class CalendarMode(Mode):
    def __init__(self, context, *, options=None):
        super().__init__(context=context, update_interval=86400)
        self._rendered_day = None
        self._options = options
        self._drawn_options = None

    def _values(self):
        opts = settings.get_all() if self._options is None else self._options
        return opts.get("calendar_first_day", "Sunday"), opts.get(
            "calendar_adjacent_opacity", 0
        )

    def render(self, now=None):
        today = (now or datetime.now()).date()
        self._drawn_options = self._values()
        first, opacity = self._drawn_options
        page = render_calendar(
            today, (self.WIDTH, self.HEIGHT), first_day=first, adjacent_opacity=opacity
        )
        self._rendered_day = today
        return page

    def _service_work(self):
        # Catch date corrections after offline startup without refreshing every minute.
        if (
            self._rendered_day != datetime.now().date()
            or self._values() != self._drawn_options
        ):
            self.request_update()

    def _next_render_deadline(self):
        # Date changes, explicit updates and force requests drive this mode.
        return float("inf")

    def _next_service_deadline(self):
        now = datetime.now()
        if now.date() != self._rendered_day:
            return monotonic()
        midnight = datetime.combine(now.date() + timedelta(days=1), wall_time.min)
        return monotonic() + min(5.0, (midnight - now).total_seconds())

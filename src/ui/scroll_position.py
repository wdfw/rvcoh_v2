"""Fixed page boundaries with a relative row offset inside each page."""


class ScrollPosition:
    def __init__(self):
        self.page = 0
        self.row_offset = 0
        self.page_size = 1

    @property
    def top(self):
        return self.page * self.page_size + self.row_offset

    @top.setter
    def top(self, value):
        self.page, self.row_offset = divmod(max(0, value), self.page_size)

    def resize(self, size, count):
        top = self.top
        self.page_size = max(1, size)
        self.top = min(top, max(0, count - 1))

    def move(self, delta, count, *, by_page=False):
        if by_page:
            last_page = max(0, count - 1) // self.page_size
            self.page = min(max(0, self.page + delta), last_page)
            self.row_offset = 0
        else:
            self.top = min(max(0, self.top + delta), max(0, count - 1))

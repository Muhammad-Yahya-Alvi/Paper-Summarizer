"""Custom Min-Heap (no heapq) used to pick the top-K items."""


class MinHeap:
    def __init__(self):
        self.data = []

    def __len__(self):
        return len(self.data)

    def peek(self):
        return self.data[0] if self.data else None

    def push(self, item):
        self.data.append(item)
        self._sift_up(len(self.data) - 1)

    def pop(self):
        if not self.data:
            raise IndexError("pop from empty heap")
        top = self.data[0]
        last = self.data.pop()
        if self.data:
            self.data[0] = last
            self._sift_down(0)
        return top

    def _sift_up(self, i):
        while i > 0:
            parent = (i - 1) // 2
            if self.data[i] < self.data[parent]:
                self.data[i], self.data[parent] = self.data[parent], self.data[i]
                i = parent
            else:
                break

    def _sift_down(self, i):
        n = len(self.data)
        while True:
            left, right, smallest = 2 * i + 1, 2 * i + 2, i
            if left < n and self.data[left] < self.data[smallest]:
                smallest = left
            if right < n and self.data[right] < self.data[smallest]:
                smallest = right
            if smallest == i:
                break
            self.data[i], self.data[smallest] = self.data[smallest], self.data[i]
            i = smallest


def top_k(pairs, k):
    """pairs: iterable of (score, item). Returns the k largest, best first.
    Keeps a min-heap of size k: O(n log k)."""
    if k <= 0:
        return []
    heap = MinHeap()
    for pair in pairs:
        if len(heap) < k:
            heap.push(pair)
        elif pair > heap.peek():
            heap.pop()
            heap.push(pair)
    result = []
    while len(heap):
        result.append(heap.pop())
    result.reverse()  # largest first
    return result

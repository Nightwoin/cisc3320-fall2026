import queue
import threading
import time

BUFFER_SIZE = 5
NUM_PRODUCERS = 3
NUM_CONSUMERS = 3
ITEMS_PER_PRODUCER = 10
STOP = None


def producer(producer_id, buffer):
    for item_number in range(ITEMS_PER_PRODUCER):
        item = (producer_id, item_number)
        buffer.put(item)
        print(f'[producer {producer_id}] produced item {item_number}', flush=True)


def consumer(consumer_id, buffer, results, results_lock):
    while True:
        item = buffer.get()
        try:
            if item is STOP:
                print(f'[consumer {consumer_id}] received stop signal - exiting', flush=True)
                return
            with results_lock:
                results.append(item)
            print(f'[consumer {consumer_id}] consumed item {item}', flush=True)
        finally:
            buffer.task_done()


def main():
    buffer = queue.Queue(maxsize=BUFFER_SIZE)
    results = []
    results_lock = threading.Lock()
    consumers = [threading.Thread(target=consumer, args=(i, buffer, results, results_lock))
                 for i in range(1, NUM_CONSUMERS + 1)]
    producers = [threading.Thread(target=producer, args=(i, buffer))
                 for i in range(1, NUM_PRODUCERS + 1)]
    start = time.perf_counter()
    for worker in consumers + producers:
        worker.start()
    for worker in producers:
        worker.join()
    for _ in consumers:
        buffer.put(STOP)
    for worker in consumers:
        worker.join()
    elapsed = time.perf_counter() - start
    expected = NUM_PRODUCERS * ITEMS_PER_PRODUCER
    assert len(results) == expected and len(set(results)) == expected
    assert buffer.empty()
    print(f'All producers and consumers finished. Produced: {expected}, consumed: {len(results)}, '
          f'buffer remaining: 0, elapsed: {elapsed:.6f} seconds')
    return elapsed


if __name__ == '__main__':
    main()

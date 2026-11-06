import multiprocessing as mp
import queue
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


def consumer(consumer_id, buffer, results):
    while True:
        item = buffer.get()
        if item is STOP:
            print(f'[consumer {consumer_id}] received stop signal - exiting', flush=True)
            return
        results.put(item)
        print(f'[consumer {consumer_id}] consumed item {item}', flush=True)


def main():
    buffer = mp.Queue(maxsize=BUFFER_SIZE)
    results = mp.Queue()
    consumers = [mp.Process(target=consumer, args=(i, buffer, results))
                 for i in range(1, NUM_CONSUMERS + 1)]
    producers = [mp.Process(target=producer, args=(i, buffer))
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
    consumed = []
    while True:
        try:
            consumed.append(results.get_nowait())
        except queue.Empty:
            break
    expected = NUM_PRODUCERS * ITEMS_PER_PRODUCER
    assert len(consumed) == expected and len(set(consumed)) == expected, 'Missing or duplicate items'
    assert buffer.empty()
    print(f'All producers and consumers finished. Produced: {expected}, consumed: {len(consumed)}, '
          f'buffer remaining: 0, elapsed: {elapsed:.6f} seconds')
    buffer.close()
    results.close()
    return elapsed


if __name__ == '__main__':
    mp.freeze_support()
    main()

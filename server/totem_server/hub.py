"""Open sockets, by wearer. One process holds them in memory (one wearer in v1). The pipelines run
in worker threads and hand messages over with push(), which is safe to call from any thread."""
import asyncio

listeners = {}      # user_id -> set of asyncio.Queue (phone app or device on /v1/listen)
agents = {}         # (user_id, target) -> asyncio.Queue (laptop or phone app on /v1/agent)
_loop = None


def bind_loop():
    global _loop
    _loop = asyncio.get_running_loop()


def _put(q, item):
    if _loop and _loop.is_running(): _loop.call_soon_threadsafe(q.put_nowait, item)
    else: q.put_nowait(item)


def has_listener(user_id):
    return bool(listeners.get(user_id))


def push_listen(user_id, message):
    for q in list(listeners.get(user_id, ())): _put(q, message)
    return has_listener(user_id)


def agent_online(user_id, target):
    return (user_id, target) in agents


def push_agent(user_id, target, message):
    q = agents.get((user_id, target))
    if q is None: return False
    _put(q, message)
    return True

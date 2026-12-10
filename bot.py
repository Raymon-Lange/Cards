"""Run the existing Agent in-process as a server-side bot.

The Agent only needs an object with getId() and send(cmd) -> Board, so instead
of a TCP `Network` it gets a LocalTransport that calls Board.play directly.
"""
import copy
import logging
import threading

from Agent import Agent

logger = logging.getLogger("GameServer.bot")


class BotStopped(BaseException):
    """Raised inside the agent loop when its game is gone.

    A BaseException so Agent's `except Exception` handlers don't swallow it.
    """


class LocalTransport:
    def __init__(self, board, player_id, lock, on_change, is_alive):
        self.board = board
        self.player_id = player_id
        self.lock = lock
        self.on_change = on_change   # called after every applied command (broadcast)
        self.is_alive = is_alive     # returns False once the game was removed

    def getId(self):
        return str(self.player_id)

    def send(self, data):
        if not self.is_alive():
            raise BotStopped()
        changed = False
        with self.lock:
            # Check again under the lock: a rematch may have reset the board
            # (and retired this bot) while we were waiting for it.
            if not self.is_alive():
                raise BotStopped()
            if data != "get":
                changed = self.board.play(data, self.player_id) is not False
            snapshot = copy.deepcopy(self.board)
        if changed:
            self.on_change()
        return snapshot


def start_bot(board, player_id, lock, on_change, is_alive, policy="greedy", delay=0.8):
    """Start a daemon thread playing `player_id` on `board`. Returns the thread."""
    transport = LocalTransport(board, player_id, lock, on_change, is_alive)

    def run():
        try:
            Agent(policy=policy, network=transport).play_loop(loop_delay=delay)
        except BotStopped:
            pass
        except Exception:
            logger.exception("Bot crashed in game %s", board.id)
        logger.info("Bot for game %s stopped", board.id)

    thread = threading.Thread(target=run, name=f"bot-{board.id}", daemon=True)
    thread.start()
    return thread

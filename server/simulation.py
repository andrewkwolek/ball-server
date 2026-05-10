import asyncio
import logging
import struct

import numpy as np
import pymunk
import pygame

logger = logging.getLogger(__name__)

FPS = 50
BALL_RADIUS = 25


class BouncingBall():
    def __init__(self):
        pygame.init()
        self._surface = pygame.Surface((600, 600))

        self._space = pymunk.Space()
        self._space.gravity = 0, 981
        self._space.iterations = 30
        self._dt = 1 / FPS

        self._create_line()
        self._create_ball()
        self._sim_time = 0.0

    def step(self) -> None:
        self._space.step(self._dt)
        self._sim_time += self._dt

    def render(self) -> np.ndarray:
        self._surface.fill(pygame.Color("white"))
        pygame.draw.line(self._surface, pygame.Color(
            "black"), (100, 500), (500, 500), 2)
        px, py = int(self._body.position.x), int(self._body.position.y)
        pygame.draw.circle(self._surface, pygame.Color(
            "red"), (px, py), BALL_RADIUS)
        return pygame.surfarray.array3d(self._surface).swapaxes(0, 1)

    def _create_line(self) -> None:
        static_body = self._space.static_body
        seg = pymunk.Segment(static_body, (100, 500), (500, 500), 10.0)
        seg.elasticity = 1.0
        seg.friction = 0.0
        self._space.add(seg)

    def _create_ball(self) -> None:
        moment = pymunk.moment_for_circle(10.0, 0, 25.0, (0, 0))
        self._body = pymunk.Body(10.0, moment)
        self._body.position = 300, 300

        ball = pymunk.Circle(self._body, 25.0)
        ball.elasticity = 1.0
        ball.friction = 1.0

        self._space.add(self._body, ball)

    @property
    def telemetry(self) -> tuple[float, float, float]:
        return (self._sim_time, float(self._body.position.x), float(self._body.position.y))


class Simulator():
    def __init__(self):
        self.ball = BouncingBall()
        self._subscribers: set[asyncio.Queue[bytes]] = set()
        self._task = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        period = 1 / FPS
        loop = asyncio.get_event_loop()
        next_tick = loop.time()
        try:
            while True:
                self.ball.step()
                t, x, y = self.ball.telemetry
                payload = struct.pack("!dff", t, x, y)
                for q in list(self._subscribers):
                    if q.full():
                        try:
                            q.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    q.put_nowait(payload)
                next_tick += period
                sleep = next_tick - loop.time()
                if sleep > 0:
                    await asyncio.sleep(sleep)
                else:
                    next_tick = loop.time()
        except asyncio.CancelledError:
            logger.info("Simulation loop cancelled")
            raise

    def subscribe(self) -> asyncio.Queue[bytes]:
        q = asyncio.Queue(maxsize=4)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q) -> None:
        self._subscribers.discard(q)

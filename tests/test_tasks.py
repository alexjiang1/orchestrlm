from nexus.tasks import TaskRegistry


async def test_task_cancellation_is_isolated() -> None:
    registry = TaskRegistry()
    first = await registry.create("first")
    second = await registry.create("second")
    assert await registry.cancel("first") is True
    assert first.cancel_event.is_set()
    assert not second.cancel_event.is_set()


async def test_finished_task_is_removed() -> None:
    registry = TaskRegistry()
    await registry.create("finished")
    await registry.finish("finished")
    assert await registry.get("finished") is None

import asyncio
import unittest
from typing import ClassVar
from unittest.mock import create_autospec

from audible_plot.source import DataListener, IterableDataSource


class IterableDataSourceTestCase(unittest.IsolatedAsyncioTestCase):
    """Tests for the iterable data source."""

    initial_data: ClassVar[list[int]] = [1, 2, 3, 4]
    data: ClassVar[list[int]] = [5, 6, 7, 8]

    async def test_sync_iterables(self):
        source = IterableDataSource(self.data, self.initial_data)
        mock = create_autospec(DataListener)
        sub = await source.subscribe(mock)

        await source.start()
        while source.is_running:
            await asyncio.sleep(0)
        await sub.dispose_async()

        mock.on_start.assert_called_once()
        mock.on_stop.assert_called_once()
        mock.on_new_data.assert_called_once_with(self.initial_data)
        for item in self.data:
            mock.on_new_row.assert_any_call(item)

        # Assertions
        self.assertEqual(source.data, self.initial_data + self.data)

import unittest
import uuid
from unittest.mock import Mock
from config_instance import ConfigInstance, watch_activation


class ConfigInstanceTests(unittest.TestCase):
    def test_duplicate_activates_owner_without_owning_window(self):
        name = 'CampusConfigTest' + uuid.uuid4().hex
        first = ConfigInstance(name)
        second = ConfigInstance(name)
        try:
            self.assertTrue(first.primary)
            self.assertFalse(second.primary)
            self.assertTrue(second.activate_existing())
            self.assertTrue(first.activation_requested())
            self.assertFalse(first.activation_requested())
        finally:
            second.close()
            first.close()
        third = ConfigInstance(name)
        try:
            self.assertTrue(third.primary)
        finally:
            third.close()

    def test_activation_restores_and_focuses_existing_window(self):
        root = Mock()
        instance = Mock()
        instance.activation_requested.return_value = True
        watch_activation(root, instance)
        root.deiconify.assert_called_once()
        root.lift.assert_called_once()
        root.focus_force.assert_called_once()

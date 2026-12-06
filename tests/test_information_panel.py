"""Read-only information panel regressions without real Tk windows or HTTP."""

import unittest
from types import SimpleNamespace
from unittest.mock import call, patch

from app import menus
from app_test_support import AppHarness


class InformationPanelTests(unittest.TestCase):
    def setUp(self):
        self.gui = AppHarness()
        self.app = self.gui.app
        self.text = self.app.text
        self.options = self.gui.factories['Text'].call_args.kwargs
        self.state = self.options.get('state', 'normal')
        self.content = ''
        # Model the Text state boundary so insertion/clearing tests catch a
        # missing temporary unlock as well as a missing return to read-only.
        self.text.config.side_effect = self.configure_text
        self.text.insert.side_effect = self.insert_text
        self.text.delete.side_effect = self.delete_text
        self.network = patch('access.requests.requests.get',
                             side_effect=AssertionError('Real HTTP forbidden'))
        self.network.start()
        self.addCleanup(self.network.stop)

    def configure_text(self, **options):
        self.state = options.get('state', self.state)

    def insert_text(self, index, value):
        if self.state == 'normal':
            self.content += value

    def delete_text(self, start, end):
        if self.state == 'normal':
            self.content = ''

    def test_information_starts_read_only_and_outside_tab_traversal(self):
        self.assertEqual(self.options.get('state'), 'disabled')
        self.assertEqual(self.options.get('takefocus'), 0)

    def test_programmatic_messages_append_and_leave_user_edits_disabled(self):
        self.app.print_text('Descrição')
        self.app.print_text('\nMensagem de erro')
        self.assertEqual(self.content, 'Descrição\nMensagem de erro')
        self.assertEqual(self.state, 'disabled')
        self.text.insert('end', 'alteração do usuário')
        self.text.delete(1.0, 'end')
        self.assertEqual(self.content, 'Descrição\nMensagem de erro')

    def test_clear_text_and_clear_all_remove_content_and_restore_read_only(self):
        for field in ('text', 'all'):
            with self.subTest(field=field):
                self.app.print_text('Mensagem anterior')
                self.text.reset_mock()
                self.app.clear(field)
                self.assertEqual(self.content, '')
                self.assertEqual(self.state, 'disabled')
                self.assertEqual(self.text.mock_calls, [
                    call.config(state='normal'), call.delete(1.0, 'end'),
                    call.config(state='disabled')])

    def test_clearing_other_panels_does_not_unlock_or_erase_information(self):
        self.app.print_text('Preservar')
        self.text.reset_mock()
        for field in ('entry', 'listbox left', 'listbox right'):
            self.app.clear(field)
        self.assertEqual(self.content, 'Preservar')
        self.assertEqual(self.state, 'disabled')
        self.assertEqual(self.text.mock_calls, [])

    def test_failed_insertion_still_restores_read_only_state(self):
        self.text.insert.side_effect = RuntimeError('insertion failed')
        with self.assertRaisesRegex(RuntimeError, 'insertion failed'):
            self.app.print_text('Mensagem')
        self.assertEqual(self.state, 'disabled')

    def test_failed_clearing_still_restores_read_only_state(self):
        self.text.delete.side_effect = RuntimeError('clearing failed')
        with self.assertRaisesRegex(RuntimeError, 'clearing failed'):
            self.app.clear('text')
        self.assertEqual(self.state, 'disabled')

    def test_tab_and_reverse_tab_exit_after_click_without_editing_content(self):
        self.app.print_text('Selecionável e copiável')
        bindings = {item.args[0]: item.args[1] for item in self.text.bind.call_args_list}
        for sequence, forward in (('<Tab>', True), ('<Shift-Tab>', False),
                                  ('<ISO_Left_Tab>', False)):
            with self.subTest(sequence=sequence):
                self.assertIn(sequence, bindings)
                self.text.reset_mock()
                result = bindings[sequence](SimpleNamespace(widget=self.text))
                target = self.text.tk_focusNext if forward else self.text.tk_focusPrev
                other = self.text.tk_focusPrev if forward else self.text.tk_focusNext
                target.assert_called_once_with()
                target.return_value.focus_set.assert_called_once_with()
                other.assert_not_called()
                self.assertEqual(result, 'break')
                self.assertEqual(self.content, 'Selecionável e copiável')
                self.assertEqual(self.state, 'disabled')
                self.text.insert.assert_not_called()
                self.text.delete.assert_not_called()
                self.text.config.assert_not_called()

    def test_native_selection_and_copy_bindings_are_not_intercepted(self):
        bindings = {item.args[0] for item in self.text.bind.call_args_list}
        self.assertTrue(bindings <= {'<Tab>', '<Shift-Tab>', '<ISO_Left_Tab>'})
        self.text.bindtags.assert_not_called()
        self.text.unbind.assert_not_called()

    def test_category_descriptions_and_search_errors_remain_visible_and_locked(self):
        self.gui.create_navigation()
        for category in ('Taxes', 'Books(ISNB)'):
            self.app.category_buttons[category].invoke()
            self.assertEqual(self.content, menus.menus_list[category][1])
            self.assertEqual(self.state, 'disabled')
        self.app.listbox_left.get.return_value = 'operação inexistente'
        self.app.botao.invoke()
        self.assertEqual(self.content, 'Selecione um item válido para consultar.')
        self.assertEqual(self.state, 'disabled')
        self.assertEqual(self.app.selected_category, 'Books(ISNB)')

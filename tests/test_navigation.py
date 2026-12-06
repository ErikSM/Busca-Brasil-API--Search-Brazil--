"""Sidebar contracts and real App flows, using simulated Tk and controlled HTTP."""

import unittest
from types import SimpleNamespace
from unittest.mock import call, patch

from access import addresses
from app import menus
from app.configuration import colors, fonts
from app_test_support import AppHarness
import test_async_search


LABELS = {
    "Bank/Stockbroker": "Bancos e Pix",
    "Address/Register": "Endereços e CNPJ",
    "Meteorology(CPTEC)": "Meteorologia",
    "Holidays": "Feriados",
    "Vehicles(FIPE)": "Veículos FIPE",
    "Books(ISNB)": "Livros",
    "Products(NCM)": "Produtos NCM",
    "Taxes": "Taxas",
}

OPERATIONS = [
    ["Todos os bancos", "Banco por codigo", "Todas as Corretoras",
     "Corretoras por CNPJ", "Participantes do pix"],
    ["Busca por CEP", "Busca por CNPJ", "Busca por DDD", "Busca por Dominio BR"],
    ["Cidades da CPTEC", "CPTEC por cidade", "Clima em capitais",
     "Clima em aeroportos por codigo", "Clima em cidade por codigo", "Onda em cidade por codigo"],
    ["Feriados por ano"],
    ["Marcas por caminhoes, carros ou moto", "Preco de veiculo por codigo FIPE", "Todas as tabelas FIPE"],
    ["Busca Livro por ISNB"],
    ["Produtos da NCM", "Produto por codigo"],
    ["Taxas oficiais", "Taxa por sigla"],
]


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.network = patch("access.requests.requests.get", side_effect=AssertionError("Real HTTP forbidden"))
        self.network.start()
        self.addCleanup(self.network.stop)
        self.client = patch("app.App.open_dict")
        self.open_dict = self.client.start()
        self.addCleanup(self.client.stop)
        self.gui = AppHarness()
        self.app = self.gui.app
        self.gui.create_navigation()

    def button(self, category):
        buttons = getattr(self.app, "category_buttons", {})
        self.assertIn(category, buttons, "Sidebar category missing")
        return buttons[category]

    def test_eight_internal_keys_have_independent_portuguese_labels(self):
        self.assertEqual(list(menus.menus_list), list(LABELS))
        self.assertEqual(getattr(menus, "category_labels", None), LABELS)
        self.assertEqual([item.kwargs['text'] for item in
                          self.gui.factories['Button'].call_args_list[1:]], list(LABELS.values()))

    def test_all_twenty_four_operations_keep_names_order_and_catalog_identity(self):
        total = 0
        for category, expected in zip(LABELS, OPERATIONS):
            with self.subTest(category=category):
                self.app.listbox_left.reset_mock()
                self.app.text.reset_mock()
                self.button(category).invoke()
                catalog, description = menus.menus_list[category]
                self.assertIs(self.app.dict_selected, catalog)
                self.assertEqual(list(catalog), expected)
                self.app.listbox_left.delete.assert_called_once_with(0, 'end')
                self.assertEqual(self.app.listbox_left.insert.call_args_list,
                                 [call('end', operation) for operation in expected])
                self.app.text.insert.assert_called_once_with('end', description)
                total += len(expected)
        self.assertEqual(total, 24)
        self.open_dict.assert_not_called()

    def test_sidebar_replaces_horizontal_menu_without_selecting_on_startup(self):
        self.assertEqual(len(getattr(self.app, 'category_buttons', {})), 8)
        self.gui.factories['Menu'].assert_not_called()
        self.assertFalse(any('menu' in item.kwargs for item in self.gui.window.config.call_args_list))
        self.assertIsNone(self.app.selected_category)
        self.assertIsNone(self.app.dict_selected)
        self.app.listbox_left.insert.assert_not_called()
        self.open_dict.assert_not_called()

    def test_categories_use_one_column_and_consistent_spacing(self):
        self.assertTrue(hasattr(self.app, 'navigation_frame'))
        for row, category in enumerate(LABELS, 1):
            button = self.button(category)
            options = self.gui.factories['Button'].call_args_list[row]
            self.assertEqual(options.args, (self.app.navigation_frame,))
            self.assertEqual(options.kwargs['font'], fonts['controls'])
            self.assertEqual(options.kwargs['anchor'], 'w')
            button.grid.assert_called_once_with(row=row, column=0, sticky='ew', pady=2)

    def test_active_style_persists_independently_of_focus_and_operation(self):
        self.button('Taxes').invoke()
        self.app.listbox_left.curselection.return_value = (1,)
        self.gui.emit(self.app.listbox_left, '<<ListboxSelect>>')
        self.gui.emit(self.button('Taxes'), '<FocusOut>')
        self.assertEqual(self.app.selected_category, 'Taxes')
        for category in LABELS:
            style = self.button(category).config.call_args.kwargs
            active = category == 'Taxes'
            self.assertEqual(style['bg'], colors['accent' if active else 'panel'])
            self.assertEqual(style['fg'], colors['on_accent' if active else 'text'])
            self.assertEqual(style['relief'], 'sunken' if active else 'flat')
            if active:
                self.assertEqual(style['activebackground'], colors['accent'])
        self.open_dict.assert_not_called()

    def test_switching_and_direct_selection_update_the_same_highlight(self):
        self.button('Taxes').invoke()
        menus._select_menu(self.app, menus.menus_list['Books(ISNB)'])
        self.assertEqual(self.app.selected_category, 'Books(ISNB)')
        self.assertIs(self.app.dict_selected, addresses.isnb_books)
        self.assertEqual(self.button('Taxes').config.call_args.kwargs['bg'], colors['panel'])
        self.assertEqual(self.button('Books(ISNB)').config.call_args.kwargs['bg'], colors['accent'])

    def test_repeated_category_does_not_reset_operation_or_information(self):
        button = self.button('Taxes')
        button.invoke()
        self.app.listbox_left.curselection.return_value = (1,)
        for widget in (self.app.listbox_left, self.app.listbox_right, self.app.entry, self.app.text):
            widget.reset_mock()
        button.invoke()
        for widget in (self.app.listbox_left, self.app.listbox_right, self.app.entry, self.app.text):
            self.assertEqual(widget.mock_calls, [])
        self.open_dict.assert_not_called()

    def test_keyboard_focus_does_not_select_and_enter_uses_category_command(self):
        for item in self.gui.factories['Button'].call_args_list[1:]:
            self.assertEqual(item.kwargs['takefocus'], 1)
            self.assertGreaterEqual(item.kwargs['highlightthickness'], 2)
            self.assertNotEqual(item.kwargs['highlightcolor'], item.kwargs['highlightbackground'])
        cases = [('Bank/Stockbroker', '<Down>', 'Address/Register'),
                 ('Bank/Stockbroker', '<Up>', 'Taxes'),
                 ('Taxes', '<Down>', 'Bank/Stockbroker'),
                 ('Taxes', '<Home>', 'Bank/Stockbroker'),
                 ('Bank/Stockbroker', '<End>', 'Taxes')]
        for source, key, target in cases:
            with self.subTest(key=key, source=source):
                target_button = self.button(target)
                target_button.focus_set.reset_mock()
                self.gui.emit(self.button(source), key)
                target_button.focus_set.assert_called_once_with()
                self.assertIsNone(self.app.dict_selected)
        self.gui.emit(self.button('Taxes'), '<Return>')
        self.assertIs(self.app.dict_selected, addresses.taxes)
        self.assertEqual(self.app.selected_category, 'Taxes')
        self.open_dict.assert_not_called()

    def test_three_columns_and_full_width_information_do_not_overlap(self):
        self.assertTrue(hasattr(self.app, 'navigation_frame'))
        for column, panel in enumerate((self.app.navigation_frame, self.app.operations_frame,
                                        self.app.results_frame)):
            grid = panel.grid.call_args.kwargs
            self.assertEqual((grid['row'], grid['column'], grid['sticky']), (0, column, 'nsew'))
        grid = self.app.information_frame.grid.call_args.kwargs
        self.assertEqual((grid['row'], grid['column'], grid['columnspan']), (1, 0, 3))
        self.gui.window.columnconfigure.assert_has_calls([
            call(0, weight=0), call(1, weight=1), call(2, weight=3)])
        self.assertLessEqual(self.gui.factories['Listbox'].call_args_list[1].kwargs['width'], 48)
        self.assertEqual(self.gui.factories['Text'].call_args.kwargs['width'], 1)

    def test_keyboard_activation_cannot_override_a_later_category_choice(self):
        for sequence in ('<space>', '<<Invoke>>'):
            with self.subTest(sequence=sequence):
                first = self.button('Bank/Stockbroker')
                handled = None
                for binding in first.bind.call_args_list:
                    if binding.args[0] == sequence:
                        handled = binding.args[1](SimpleNamespace(widget=first))
                # Tk 8.6 ButtonInvoke defers its command by 100 ms unless the
                # widget binding returns break. Drive that callback explicitly.
                if handled != 'break':
                    self.gui.window.after(100, first.invoke)
                self.gui.emit(first, '<Down>')
                self.gui.emit(self.button('Address/Register'), '<Return>')
                for _ in range(len(self.gui.pending)):
                    self.gui.run_next()
                self.assertEqual(self.app.selected_category, 'Address/Register')
                self.assertIs(self.app.dict_selected, addresses.address_and_register)
                self.open_dict.assert_not_called()

    def test_build_is_idempotent_and_preserves_public_widgets_and_selection(self):
        names = ('listbox_left', 'listbox_right', 'entry', 'text', 'botao', 'label_left',
                 'label_right', 'results_x_scrollbar', 'operations_frame', 'results_frame',
                 'information_frame')
        before = {name: getattr(self.app, name) for name in names}
        self.button('Taxes').invoke()
        self.gui.create_navigation()
        self.assertEqual(len(self.gui.buttons), 9)
        for name, widget in before.items():
            self.assertIs(getattr(self.app, name), widget)
        self.assertEqual(self.app.selected_category, 'Taxes')
        self.assertEqual(self.gui.factories['Scrollbar'].call_count, 4)

    def test_legacy_selection_before_build_is_reflected_without_reset(self):
        gui = AppHarness()
        app = gui.app
        menus._select_menu(app, menus.menus_list['Taxes'])
        app.listbox_left.reset_mock()
        gui.create_navigation()
        self.assertEqual(getattr(app, 'selected_category', None), 'Taxes')
        self.assertEqual(app.category_buttons['Taxes'].config.call_args.kwargs['bg'], colors['accent'])
        app.listbox_left.delete.assert_not_called()
        self.assertIs(app.dict_selected, addresses.taxes)


class NavigationFlowTests(test_async_search.AsyncSearchTests):
    def setUp(self):
        super().setUp()
        self.gui.create_navigation()

    def choose_category(self, category):
        buttons = getattr(self.app, 'category_buttons', {})
        self.assertIn(category, buttons, 'Sidebar category missing')
        buttons[category].invoke()

    def select(self, operation='Todos os bancos', catalog=addresses.bank_and_stockbroker):
        category = next(key for key, value in menus.menus_list.items() if value[0] is catalog)
        self.choose_category(category)
        self.app.listbox_left.get.return_value = operation
        self.app.listbox_left.curselection.return_value = (tuple(catalog).index(operation),)
        self.app.botao.invoke()

    def assert_stale_inert(self, stale):
        self.app.listbox_right.reset_mock()
        self.app.text.reset_mock()
        self.app.label_right.reset_mock()
        before = dict(self.gui.pending)
        callback, args = stale
        callback(*args)
        self.app.listbox_right.insert.assert_not_called()
        self.app.text.insert.assert_not_called()
        self.app.label_right.config.assert_not_called()
        self.assertEqual(self.gui.pending, before)

    def test_sidebar_query_button_runs_all_parameterless_operations(self):
        self.open_dict.return_value = ['resultado']
        count = 0
        for catalog, _ in menus.menus_list.values():
            for operation, (url, parameterized, _) in catalog.items():
                if parameterized:
                    continue
                with self.subTest(operation=operation):
                    self.open_dict.reset_mock()
                    self.app.listbox_right.reset_mock()
                    self.select(operation, catalog)
                    self.complete()
                    self.open_dict.assert_called_once_with(url)
                    self.app.listbox_right.insert.assert_called_once_with('end', '1. resultado')
                    count += 1
        self.assertEqual(count, 8)

    def test_sidebar_query_button_preserves_all_sixteen_parameterized_operations(self):
        self.test_parameter_validation_precedes_thread_creation_and_normalizes_all_operations()
        self.assertEqual(len(self.gui.threads), 16)

    def test_switch_cancels_delayed_http_success_or_error_even_after_returning(self):
        for error in (None, RuntimeError('stale failure')):
            with self.subTest(error=error):
                fetch, started, release = self.delayed_response(['antigo'], error)
                self.open_dict.side_effect = fetch
                self.select()
                self.assertTrue(started.wait(timeout=5))
                stale = next(iter(self.gui.pending.values()))
                self.choose_category('Taxes')
                self.assertFalse(self.gui.pending)
                self.app.label_right.config.assert_called_with(text='Consulta cancelada.')
                self.choose_category('Bank/Stockbroker')
                self.open_dict.side_effect = None
                self.open_dict.return_value = ['novo']
                self.select()
                release.set()
                self.complete()
                self.app.listbox_right.insert.assert_called_once_with('end', '1. novo')
                self.assert_stale_inert(stale)

    def test_switch_closes_submitted_and_unsubmitted_forms_and_ignores_old_submit(self):
        for submitted in (False, True):
            with self.subTest(submitted=submitted):
                dialog, entry, submit = self.parameter_form()
                if submitted:
                    fetch, started, release = self.delayed_response(['antigo'])
                    self.open_dict.side_effect = fetch
                    submit()
                    self.assertTrue(started.wait(timeout=5))
                    stale = next(iter(self.gui.pending.values()))
                self.choose_category('Taxes')
                dialog.destroy.assert_called_once_with()
                self.assertIsNone(self.app.field_toplevel)
                self.assertFalse(self.gui.pending)
                entry.reset_mock()
                submit()
                entry.get.assert_not_called()
                if submitted:
                    release.set()
                    self.gui.finish_workers(self)
                    self.assert_stale_inert(stale)
                else:
                    self.open_dict.assert_not_called()

    def test_switch_discards_latest_pending_query_without_exceeding_two_workers(self):
        dialog, entry, submit, gates, activity, workers = self.saturated_parameter_requests()
        stale = next(iter(self.gui.pending.values()))
        self.choose_category('Taxes')
        self.assertIsNone(self.app._pending_query)
        self.assertFalse(self.gui.pending)
        dialog.destroy.assert_called_once_with()
        for key in ('001', '002'):
            gates[key][1].set()
        self.gui.finish_workers(self)
        self.assert_stale_inert(stale)
        self.assertFalse(gates['003'][0].is_set())
        self.assertEqual(self.open_dict.call_count, 2)
        self.assertEqual(activity['peak'], 2)

    def test_switch_cancels_partial_display_and_dequeued_batch_in_both_query_paths(self):
        for parameterized in (False, True):
            with self.subTest(parameterized=parameterized):
                self.open_dict.return_value = list(range(250))
                if parameterized:
                    dialog, entry, submit = self.parameter_form()
                    submit()
                else:
                    self.select()
                self.gui.finish_workers(self)
                self.gui.run_next()
                self.assertEqual(self.app.listbox_right.insert.call_count, 100)
                stale = next(iter(self.gui.pending.values()))
                self.choose_category('Taxes')
                self.assertFalse(self.gui.pending)
                self.choose_category('Bank/Stockbroker')
                self.assert_stale_inert(stale)

    def test_repeated_category_keeps_pending_query_and_parameter_form(self):
        dialog, entry, submit = self.parameter_form()
        fetch, started, release = self.delayed_response(['atual'])
        self.open_dict.side_effect = fetch
        submit()
        self.assertTrue(started.wait(timeout=5))
        before = dict(self.gui.pending)
        self.choose_category('Bank/Stockbroker')
        self.assertEqual(self.gui.pending, before)
        self.assertIs(self.app.field_toplevel, dialog)
        dialog.destroy.assert_not_called()
        release.set()
        self.complete()
        self.app.listbox_right.insert.assert_called_once_with('end', '1. atual')
        self.assertEqual(self.open_dict.call_count, 1)

    def test_repeated_category_keeps_incremental_display_and_focus_does_not_cancel(self):
        self.open_dict.return_value = list(range(250))
        self.select()
        self.gui.finish_workers(self)
        self.gui.run_next()
        before = dict(self.gui.pending)
        self.choose_category('Bank/Stockbroker')
        self.gui.emit(self.app.category_buttons['Bank/Stockbroker'], '<Down>')
        self.assertEqual(self.app.selected_category, 'Bank/Stockbroker')
        self.assertEqual(self.gui.pending, before)
        self.gui.run_next()
        self.gui.run_next()
        self.assertFalse(self.gui.pending)
        self.assertEqual(self.app.listbox_right.insert.call_args_list,
                         [call('end', f'{n + 1}. {n}') for n in range(250)])
        self.assertEqual(self.open_dict.call_count, 1)


def load_tests(loader, tests, pattern):
    suite = loader.loadTestsFromTestCase(NavigationTests)
    suite.addTests(NavigationFlowTests(name) for name in NavigationFlowTests.__dict__
                   if name.startswith('test_'))
    return suite

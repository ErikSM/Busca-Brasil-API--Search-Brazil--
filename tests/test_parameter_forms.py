import unittest
from unittest.mock import call

from access import addresses
from app import menus
from app.configuration import colors, fonts
from app.input_validation import validate_bank_code
import test_async_search


class ParameterFormTests(test_async_search.AsyncSearchTests):
    def form_labels(self, entry):
        return [(options, label) for parent, options, label in self.gui.labels
                if parent is entry.master]

    def test_form_layout_palette_and_fonts(self):
        dialog, entry, _ = self.parameter_form()
        dialog.title.assert_called_once_with("Banco por codigo")
        dialog.config.assert_called_once_with(bg=colors["panel"])
        self.assertEqual(self.gui.factories["Frame"].call_args.args, (dialog,))
        title, instruction, feedback = self.form_labels(entry)
        for (options, label), row, font, color in (
                (title, 0, "title", "text"), (instruction, 1, "controls", "secondary"),
                (feedback, 3, "controls", "error")):
            self.assertEqual(options["font"], fonts[font])
            self.assertEqual(options["bg"], colors["panel"])
            self.assertEqual(options["fg"], colors[color])
            self.assertEqual(label.grid.call_args.kwargs["row"], row)
        self.assertEqual(title[0]["text"], "Banco por codigo")
        self.assertIn("parâmetro", instruction[0]["text"])
        self.assertEqual(feedback[0]["text"], "")
        options = self.gui.factories["Entry"].call_args.kwargs
        for key, color in (("bg", "surface"), ("fg", "text"), ("highlightbackground", "border"),
                           ("highlightcolor", "accent"), ("insertbackground", "text")):
            self.assertEqual(options[key], colors[color])
        self.assertEqual(options["font"], fonts["controls"])
        self.assertEqual(entry.grid.call_args.kwargs["row"], 2)
        for column, name, bg, fg in ((0, "Consultar", "accent", "on_accent"),
                                     (1, "Cancelar", "surface", "text")):
            button = self.gui.form_button(entry, name)
            self.assertEqual(button.grid.call_args.kwargs["row"], 4)
            self.assertEqual(button.grid.call_args.kwargs["column"], column)
            self.assertEqual(button.cget("bg"), colors[bg])
            self.assertEqual(button.cget("fg"), colors[fg])
            self.assertEqual(button.cget("font"), fonts["controls"])

    def test_centering_uses_parent_content_frame_and_monitor_work_area(self):
        bounds = self.gui.factories["_dialog_work_area"]
        for origin, area, expected in (
                ((100, 50), (0, 0, 1920, 1040), "+392+281"),
                ((1700, 900), (0, 0, 1920, 1040), "+1504+802"),
                ((-1500, -600), (0, 40, 1920, 1080), "+0+40"),
                ((-1800, 50), (-1920, 0, 0, 1040), "+-1508+281")):
            with self.subTest(origin=origin):
                self.gui.window.winfo_rootx.return_value, self.gui.window.winfo_rooty.return_value = origin
                bounds.return_value = (*area, 16, 38)
                dialog, entry, _ = self.parameter_form()
                bounds.assert_called_with(self.gui.window, dialog)
                dialog.minsize.assert_called_once_with(400, 200)
                dialog.geometry.assert_called_once_with(expected)
                dialog.deiconify.assert_called_once_with()
                entry.focus_set.assert_called_once_with()

    def test_native_tab_order_and_entry_editing_bindings(self):
        dialog, entry, _ = self.parameter_form()
        # Tk traverses focusable siblings in creation order (reversed for Shift+Tab).
        self.assertEqual(self.gui.factories["Entry"].call_args.kwargs["takefocus"], 1)
        self.assertEqual([button.cget("text") for button in self.gui.buttons
                          if button.master is entry.master], ["Consultar", "Cancelar"])
        for button in (self.gui.form_button(entry, "Consultar"), self.gui.form_button(entry, "Cancelar")):
            self.assertEqual(button.cget("takefocus"), 1)
        for widget in (entry, self.gui.form_button(entry, "Consultar"),
                       self.gui.form_button(entry, "Cancelar"), dialog):
            bindings = {binding.args[0] for binding in widget.bind.call_args_list}
            self.assertLessEqual(bindings, {"<Return>", "<Escape>", "<Destroy>"})
            widget.bindtags.assert_not_called()
        entry.focus_set.assert_called_once_with()

    def test_invalid_click_then_enter_reuses_form_and_finishes_incremental_display(self):
        dialog, entry, submit = self.parameter_form("ABC")
        feedback = self.form_labels(entry)[2][1]
        entry.focus_set.reset_mock()
        with self.assertRaises(ValueError) as rejected:
            validate_bank_code("ABC")
        submit()
        self.assertIs(self.app.field_toplevel, dialog)
        feedback.config.assert_called_once_with(text=str(rejected.exception))
        entry.focus_set.assert_called_once_with()
        self.app.label_right.config.assert_called_with(text="Entrada inválida.")
        self.assertFalse(self.app._progress_active)
        self.assertFalse(self.gui.threads)
        self.open_dict.assert_not_called()

        entry.get.return_value = "001"
        self.open_dict.return_value = list(range(250))
        self.assertEqual(self.gui.emit(entry, "<Return>"), "break")
        feedback.config.assert_called_with(text="")
        self.assertEqual(feedback.config.call_count, 2)
        dialog.destroy.assert_not_called()
        self.gui.finish_workers(self)
        self.open_dict.assert_called_once_with(addresses.bank_and_stockbroker["Banco por codigo"][0], "001")
        self.gui.run_next()
        dialog.destroy.assert_called_once_with()
        self.app.label_right.config.assert_called_with(text="Exibindo resultados...")
        while self.gui.pending:
            self.gui.run_next()
        self.assertEqual(self.app.listbox_right.insert.call_args_list,
                         [call("end", f"{n + 1}. {n}") for n in range(250)])
        self.app.label_right.config.assert_called_with(text="Consulta concluída.")

    def test_enter_and_repeated_clicks_share_one_active_normalized_query(self):
        dialog, entry, submit = self.parameter_form()
        fetch, started, release = self.delayed_response(["ok"])
        self.open_dict.side_effect = fetch
        confirm = self.gui.form_button(entry, "Consultar")
        self.assertEqual(self.gui.emit(confirm, "<Return>"), "break")
        self.assertTrue(started.wait(timeout=5))
        pending = dict(self.gui.pending)
        entry.get.return_value = " 001 "
        for control in (entry, confirm):
            self.assertEqual(self.gui.emit(control, "<Return>"), "break")
        submit()
        submit()
        self.assertEqual(self.gui.pending, pending)
        self.assertEqual(len(self.gui.threads), 1)
        release.set()
        self.complete()
        self.open_dict.assert_called_once()
        dialog.destroy.assert_called_once_with()

    def test_enter_on_cancel_closes_once_without_submitting(self):
        dialog, entry, _ = self.parameter_form("001")
        cancel = self.gui.form_button(entry, "Cancelar")
        self.assertEqual(self.gui.emit(cancel, "<Return>"), "break")
        self.assertIsNone(self.app.field_toplevel)
        dialog.destroy.assert_called_once_with()

        replacement, _, _ = self.parameter_form()
        self.gui.emit(cancel, "<Return>")
        self.gui.emit(entry, "<Return>")
        self.assertIs(self.app.field_toplevel, replacement)
        dialog.destroy.assert_called_once_with()
        entry.get.assert_not_called()
        self.assertFalse(self.gui.threads)
        self.open_dict.assert_not_called()

    def test_each_close_action_discards_ready_response_and_old_key_bindings(self):
        for action in ("Cancelar", "Escape", "X"):
            with self.subTest(action=action):
                dialog, entry, submit = self.parameter_form()
                self.open_dict.return_value = ["obsoleto"]
                submit()
                self.gui.finish_workers(self)
                poll, args = next(iter(self.gui.pending.values()))
                if action == "Cancelar":
                    self.gui.form_button(entry, action).invoke()
                elif action == "Escape":
                    self.assertEqual(self.gui.emit(dialog, "<Escape>"), "break")
                else:
                    self.gui.close(dialog)
                self.app.label_right.config.assert_called_with(text="Consulta cancelada.")
                self.assertFalse(self.app._progress_active)
                self.assertFalse(self.gui.pending)
                replacement, _, _ = self.parameter_form()
                entry.get.reset_mock()
                self.open_dict.reset_mock()
                self.gui.emit(entry, "<Return>")
                self.gui.emit(dialog, "<Escape>")
                self.gui.close(dialog)
                poll(*args)
                self.assertIs(self.app.field_toplevel, replacement)
                entry.get.assert_not_called()
                self.open_dict.assert_not_called()
                self.app.listbox_right.insert.assert_not_called()
                dialog.destroy.assert_called_once_with()

    def test_changing_selection_after_validation_ignores_old_keys(self):
        for change in ("category", "operation"):
            with self.subTest(change=change):
                dialog, entry, submit = self.parameter_form("ABC")
                self.gui.emit(entry, "<Return>")
                self.assertIs(self.app.field_toplevel, dialog)
                if change == "category":
                    menus._select_menu(self.app, menus.menus_list["Taxes"])
                else:
                    self.app.listbox_left.curselection.return_value = (0,)
                    self.gui.emit(self.app.listbox_left, "<<ListboxSelect>>")
                dialog.destroy.assert_called_once_with()
                replacement, _, _ = self.parameter_form()
                entry.get.reset_mock()
                submit()
                self.gui.emit(entry, "<Return>")
                self.gui.emit(dialog, "<Escape>")
                entry.get.assert_not_called()
                self.assertIs(self.app.field_toplevel, replacement)
                self.open_dict.assert_not_called()


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(ParameterFormTests(name) for name in ParameterFormTests.__dict__
                              if name.startswith("test_"))

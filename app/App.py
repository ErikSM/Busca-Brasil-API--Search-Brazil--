import sys
from tkinter import *
from tkinter.ttk import Progressbar, Style
from queue import Empty, Queue
from threading import Thread
from time import perf_counter
from requests.exceptions import ConnectionError, Timeout, HTTPError, JSONDecodeError

from access.requests import open_dict
from app.configuration import strings, colors, fonts
from app.input_validation import VALIDATORS
from app.result_formatting import iter_format_result


def query_error_message(error):
    if isinstance(error, Timeout):
        return "Tempo limite excedido. Tente novamente."
    if isinstance(error, ConnectionError):
        return "Não foi possível conectar à internet. Verifique sua conexão e tente novamente."
    if isinstance(error, JSONDecodeError):
        return "O serviço retornou uma resposta JSON inválida. Tente novamente."
    if isinstance(error, HTTPError):
        status = error.response.status_code if error.response is not None else None
        messages = {
            400: "Solicitação inválida. Confira os dados informados.",
            404: "Recurso não encontrado.",
            429: "Limite de requisições atingido. Aguarde e tente novamente.",
        }
        if status in (500, 502, 503, 504):
            return "Serviço temporariamente indisponível. Tente novamente mais tarde."
        if status in messages:
            return messages[status]
    return "Ocorreu um erro inesperado. Tente novamente."


def _dialog_work_area(parent, dialog):
    """Work rectangle and space occupied by the native window frame."""
    if sys.platform == "win32":
        from ctypes import Structure, byref, sizeof, windll
        from ctypes.wintypes import DWORD, HANDLE, HWND, RECT

        class MonitorInfo(Structure):
            _fields_ = [("size", DWORD), ("monitor", RECT), ("work", RECT), ("flags", DWORD)]

        user32 = windll.user32
        user32.MonitorFromWindow.restype = HANDLE
        monitor = user32.MonitorFromWindow(HWND(parent.winfo_id()), 2)  # nearest monitor
        info = MonitorInfo()
        info.size = sizeof(info)
        if user32.GetMonitorInfoW(HANDLE(monitor), byref(info)):
            # Reserve a standard decorated frame before the new window is mapped.
            frame = RECT()
            overlapped_window = 0x00CF0000  # WS_OVERLAPPEDWINDOW
            if hasattr(user32, "AdjustWindowRectExForDpi"):
                dpi = user32.GetDpiForWindow(HWND(parent.winfo_id()))
                user32.AdjustWindowRectExForDpi(byref(frame), overlapped_window, False, 0, dpi)
            else:
                user32.AdjustWindowRectEx(byref(frame), overlapped_window, False, 0)
            work = info.work
            return (work.left, work.top, work.right, work.bottom,
                    frame.right - frame.left, frame.bottom - frame.top)

    left, top = dialog.winfo_vrootx(), dialog.winfo_vrooty()
    return left, top, left + dialog.winfo_vrootwidth(), top + dialog.winfo_vrootheight(), 0, 0


class App:

    _RESULT_BATCH_SIZE = 100
    _RESULT_TIME_BUDGET = 0.008
    _RESULT_DELAY_MS = 1

    def __init__(self):

        self.color = colors
        self.strings = strings

        self.dict_selected = None
        self.selected_category = None
        self.category_buttons = {}

        self.api_address = None
        self.api_need_complement = None
        self.api_string = None

        self.field_toplevel = None
        self.captured_to_toplevel = None
        self._quick_selection = None

        self._query_results = None
        self._query_selection = None
        self._query_with_complement = False
        self._query_after_id = None
        self._query_workers = []
        self._pending_query = None
        self._closed = False
        self._result_generation = 0
        self._result_lines = None
        self._result_selection = None
        self._result_after_id = None

        self.window = Tk()
        self.window.protocol("WM_DELETE_WINDOW", self._close)
        self.window.bind("<Destroy>", self._on_window_destroy, add="+")
        self.window.title('Busca Brasil')
        self.window.resizable(True, True)
        self.window.minsize(860, 600)
        surface_style = dict(
            bg=self.color['surface'], fg=self.color['text'], relief=FLAT,
            highlightbackground=self.color['border'],
            highlightcolor=self.color['accent'], highlightthickness=1,
            selectbackground=self.color['accent'],
            selectforeground=self.color['on_accent'])
        scrollbar_style = dict(
            bg=self.color['border'], activebackground=self.color['accent'],
            troughcolor=self.color['surface'], bd=0, relief=FLAT,
            highlightthickness=0)

        self.window.config(bg=self.color['background'])

        self.window.columnconfigure(0, weight=0)
        self.window.columnconfigure(1, weight=1)
        self.window.columnconfigure(2, weight=3)
        self.window.rowconfigure(0, weight=3)
        self.window.rowconfigure(1, weight=1)

        self.navigation_frame = Frame(self.window, bg=self.color['panel'], padx=8, pady=8,
                                      highlightbackground=self.color['border'], highlightthickness=1)
        self.navigation_frame.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        self.navigation_frame.columnconfigure(0, weight=1)

        self.operations_frame = Frame(self.window, bg=self.color['panel'], padx=8, pady=8,
                                      highlightbackground=self.color['border'], highlightthickness=1)
        self.operations_frame.grid(row=0, column=1, sticky="nsew", padx=8, pady=8)
        self.operations_frame.columnconfigure(0, weight=1)
        self.operations_frame.rowconfigure(2, weight=1)

        self.results_frame = Frame(self.window, bg=self.color['panel'], padx=8, pady=8,
                                      highlightbackground=self.color['border'], highlightthickness=1)
        self.results_frame.grid(row=0, column=2, sticky="nsew", padx=8, pady=8)
        self.results_frame.columnconfigure(0, weight=1)
        self.results_frame.rowconfigure(1, weight=1)

        self.information_frame = Frame(self.window, bg=self.color['panel'], padx=8, pady=8,
                                      highlightbackground=self.color['border'], highlightthickness=1)
        self.information_frame.grid(row=1, column=0, columnspan=3,
                                    sticky="nsew", padx=8, pady=8)
        self.information_frame.columnconfigure(0, weight=1)
        self.information_frame.rowconfigure(0, weight=1)

        self.label_left = Label(self.operations_frame, text=self.strings['label list left'],
                                bg=self.color['panel'], fg=self.color['text'],
                                font=fonts['title'], pady=8)
        self.label_left.grid(row=0, column=0, columnspan=2)

        self.entry = Entry(self.operations_frame, width=34, bd=0, state=DISABLED,
                           font=fonts['controls'],
                           disabledbackground=self.color['panel'],
                           disabledforeground=self.color['secondary'],
                           **surface_style)
        self.entry.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        self.listbox_left = Listbox(self.operations_frame, height=14, width=34, bd=0,
                                    font=fonts['controls'],
                                    **surface_style)
        self.listbox_left.grid(row=2, column=0, sticky="nsew")
        y_axis = Scrollbar(self.operations_frame, orient=VERTICAL, command=self.listbox_left.yview,
                           **scrollbar_style)
        y_axis.grid(row=2, column=1, sticky=N + S)
        self.listbox_left.config(yscrollcommand=y_axis.set)
        self.listbox_left.bind("<<ListboxSelect>>", self._on_operation_selected)

        self.botao = Button(self.operations_frame, text='Consultar', command=self.search,
                            font=fonts['controls'], bg=self.color['accent'],
                            fg=self.color['on_accent'], activebackground=self.color['secondary'],
                            activeforeground=self.color['on_accent'],
                            highlightbackground=self.color['border'],
                            highlightcolor=self.color['accent'], highlightthickness=2,
                            bd=0, relief=FLAT, padx=16, pady=8)
        self.botao.grid(row=3, column=0, columnspan=2, pady=(8, 0))

        self.label_right = Label(self.results_frame, text=self.strings['label list right'],
                                 bg=self.color['panel'], fg=self.color['text'],
                                font=fonts['title'], pady=8)
        self.label_right.grid(row=0, column=0, columnspan=2)

        style = Style(self.window)
        progress_style = 'Query.Horizontal.TProgressbar'
        # Use colorable elements only for this widget, including on Windows.
        for element in ('trough', 'pbar'):
            style.element_create('Query.' + element, 'from', 'clam',
                                 'Horizontal.Progressbar.' + element)
        style.layout(progress_style, [('Query.trough', {'sticky': 'nswe', 'children': [
            ('Query.pbar', {'side': 'left', 'sticky': 'ns'})]})])
        style.configure(progress_style, background=self.color['accent'],
                        troughcolor=self.color['surface'], thickness=5)
        self.query_progress = Progressbar(self.results_frame, mode='indeterminate',
                                         style=progress_style, takefocus=False)
        self.query_progress.grid(row=3, column=0, sticky='ew', pady=(4, 0))
        self._progress_active = False

        self.listbox_right = Listbox(self.results_frame, height=18, width=42, bd=0,
                                     font=fonts['technical'],
                                     **surface_style)
        self.listbox_right.grid(row=1, column=0, sticky="nsew")
        y_axis = Scrollbar(self.results_frame, orient=VERTICAL, command=self.listbox_right.yview,
                           **scrollbar_style)
        y_axis.grid(row=1, column=1, sticky=N + S)
        self.listbox_right.config(yscrollcommand=y_axis.set)
        self.results_x_scrollbar = Scrollbar(
            self.results_frame, orient=HORIZONTAL, command=self.listbox_right.xview,
                           **scrollbar_style)
        self.results_x_scrollbar.grid(row=2, column=0, sticky="ew")
        self.listbox_right.config(xscrollcommand=self.results_x_scrollbar.set)

        self.text = Text(self.information_frame, height=6, width=1, bd=0,
                         state=DISABLED, takefocus=0,
                         font=fonts['technical'], padx=8, pady=8,
                         insertbackground=self.color['text'],
                         **surface_style)
        self.text.grid(row=0, column=0, sticky="nsew")
        self.text.bind("<Tab>", self._leave_information)
        for sequence in ("<Shift-Tab>", "<ISO_Left_Tab>"):
            self.text.bind(sequence, lambda event: self._leave_information(event, reverse=True))
        y_axis = Scrollbar(self.information_frame, orient=VERTICAL, command=self.text.yview,
                           **scrollbar_style)
        y_axis.grid(row=0, column=1, sticky=N + S)
        self.text.config(yscrollcommand=y_axis.set)

    def _leave_information(self, event, reverse=False):
        target = event.widget.tk_focusPrev() if reverse else event.widget.tk_focusNext()
        target.focus_set()
        return "break"

    def clear(self, text_field="all"):
        if text_field in ("all", "listbox left"):
            self._invalidate_query()
            self._close_quick_window()
        self.entry.config(state=NORMAL)

        if text_field in ("all", "text"):
            self.text.config(state=NORMAL)
            try:
                self.text.delete(1.0, END)
            finally:
                self.text.config(state=DISABLED)

        if text_field == "all":
            self.listbox_right.delete(0, END)
            self.listbox_left.delete(0, END)
            self.entry.delete(0, END)
        elif text_field == "listbox left":
            self.listbox_left.delete(0, END)
        elif text_field == "listbox right":
            self.listbox_right.delete(0, END)
        elif text_field == "entry":
            self.entry.delete(0, END)
        else:
            pass

        self.entry.config(state=DISABLED)

    def print_text(self, text):
        self.text.config(state=NORMAL)
        try:
            self.text.insert(END, text)
        finally:
            self.text.config(state=DISABLED)

    def print_entry(self, text):
        self.entry.config(state=NORMAL)
        self.entry.insert(END, text)
        self.entry.config(state=DISABLED)

    def search(self):
        if self._closed:
            return
        self._invalidate_query()
        self._close_quick_window()
        self.clear("listbox right")
        selected = self.listbox_left.get(ANCHOR)

        try:
            self.api_string = self.dict_selected[selected][2]
            self.api_need_complement = self.dict_selected[selected][1]
            self.api_address = self.dict_selected[selected][0]
        except Exception as ex:
            self.clear("text")
            self.print_text("Selecione um item válido para consultar.")

            self.clear("listbox right")
            self.listbox_right.insert(END, "Erro de acesso")
        else:
            self.clear("text")
            self.print_text(self.api_string)
            self.print_text("\n\n\n")

            if not self.api_need_complement:
                self.clear("entry")
                self.print_entry(f'../{selected}>')
                self.clear("listbox right")
                self._start_query(self.api_address)
            else:
                self.clear("entry")
                self.print_entry(f'../{selected}>')
                self._quick_window(selected)

    def _query_status(self, message, color, active=False):
        self.label_right.configure(fg=self.color[color])
        self.label_right.config(text=message)
        self._set_progress(active)

    def _set_progress(self, active):
        if active != self._progress_active:
            if active:
                self.query_progress.start()
            else:
                self.query_progress.stop()
            self._progress_active = active

    def _start_query(self, address, complement=None):
        self._invalidate_query()
        results = Queue()
        self._query_results = results
        self._query_selection = (self.listbox_left.curselection() if complement is None
                                 else self._quick_selection)
        self._query_with_complement = complement is not None
        self._pending_query = (address, results, complement)
        self._query_status("Aguardando disponibilidade para consultar...", "warning", active=True)
        self._dispatch_pending_query()
        self._query_after_id = self.window.after(100, self._poll_query, results)

    def _dispatch_pending_query(self):
        if self._closed or self._pending_query is None:
            return
        # Only the main thread manages slots; finished workers are never joined here.
        self._query_workers = [worker for worker in self._query_workers if worker.is_alive()]
        if len(self._query_workers) < 2:
            worker = Thread(target=self._fetch_query, args=self._pending_query, daemon=True)
            self._pending_query = None
            self._query_status("Consultando...", "accent", active=True)
            worker.start()
            self._query_workers.append(worker)

    @staticmethod
    def _fetch_query(address, results, complement=None):
        # The worker receives only request data and the queue, never Tk widgets.
        try:
            result = open_dict(address) if complement is None else open_dict(address, complement)
        except Exception as ex:
            results.put((None, ex))
        else:
            results.put((result, None))

    def _poll_query(self, results):
        # A queue identifies one request, including repeated searches of the same item.
        if self._closed or results is not self._query_results:
            return
        self._query_after_id = None
        self._dispatch_pending_query()
        try:
            result, error = results.get_nowait()
        except Empty:
            self._query_after_id = self.window.after(100, self._poll_query, results)
            return

        with_complement = self._query_with_complement
        selection = self._query_selection
        self._invalidate_query(cancelled=False)
        if error is not None:
            self._query_status("Não foi possível concluir a consulta.", "error")
        if with_complement:
            self._finish_quick_query(result, error, selection)
        elif error is not None:
            self.clear("text")
            self.print_text(query_error_message(error))
        else:
            self._show_result(result, selection)

    def _invalidate_query(self, cancelled=True):
        if (self._query_results is not None or self._result_lines is not None) and not self._closed and cancelled:
            self._query_status("Consulta cancelada.", "secondary")
        self._cancel_result()
        self._pending_query = None
        self._query_results = None
        self._query_selection = None
        self._query_with_complement = False
        if self._query_after_id is not None:
            try:
                self.window.after_cancel(self._query_after_id)
            except TclError:
                # The root may already be in the process of being destroyed.
                pass
            self._query_after_id = None

    def _on_operation_selected(self, event):
        if self._closed:
            return
        selection = self.listbox_left.curselection()
        # Selecting parameter text or output can take PRIMARY selection.
        if not selection and (self.field_toplevel is not None or self._result_lines is not None):
            return
        if ((self._query_results is not None and selection != self._query_selection)
                or (self.field_toplevel is not None and selection != self._quick_selection)
                or (self._result_lines is not None and selection != self._result_selection)):
            self._invalidate_query()
            self._close_quick_window()

    def _close(self):
        if self._closed:
            return
        self._set_progress(False)
        self._closed = True
        self._invalidate_query()
        self._close_quick_window()
        self.window.destroy()

    def _on_window_destroy(self, event):
        if event.widget is self.window:
            self._progress_active = False
            self._closed = True
            self.field_toplevel = None
            self._quick_selection = None
            self._invalidate_query()
        elif event.widget is self.field_toplevel:
            self.field_toplevel = None
            self._quick_selection = None
            self._invalidate_query()

    def _close_quick_window(self, dialog=None):
        if dialog is not None and dialog is not self.field_toplevel:
            return
        dialog = self.field_toplevel
        self.field_toplevel = None
        self._quick_selection = None
        if dialog is not None:
            self._invalidate_query()
            dialog.destroy()

    def _quick_window(self, search):
        if self._closed:
            return
        self._close_quick_window()
        self.selected_operation = search
        dialog = self.field_toplevel = Toplevel(self.window)
        self._quick_selection = self.listbox_left.curselection()
        dialog.bind("<Destroy>", self._on_window_destroy, add="+")
        dialog.withdraw()
        dialog.title(search)
        dialog.resizable(False, False)
        panel = self.color['panel']
        dialog.config(bg=panel)
        body = Frame(dialog, bg=panel, padx=16, pady=12)
        body.grid()
        body.columnconfigure(0, weight=1)

        title = Label(body, text=search, bg=panel, fg=self.color['text'], font=fonts['title'])
        title.grid(row=0, column=0, columnspan=2, sticky="w")
        instruction = Label(body, text="Informe o parâmetro da consulta.", bg=panel,
                            fg=self.color['secondary'], font=fonts['controls'])
        instruction.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 4))

        focus_style = dict(font=fonts['controls'], takefocus=1, bd=0, relief=FLAT,
                           highlightbackground=self.color['border'],
                           highlightcolor=self.color['accent'], highlightthickness=2)
        entry = Entry(body, width=40, bg=self.color['surface'], fg=self.color['text'],
                      insertbackground=self.color['text'], selectbackground=self.color['accent'],
                      selectforeground=self.color['on_accent'], **focus_style)
        entry.grid(row=2, column=0, columnspan=2, sticky="ew", ipady=4)
        feedback = Label(body, text="", bg=panel, fg=self.color['error'], font=fonts['controls'],
                         height=2, width=1, anchor="nw", justify=LEFT)
        feedback.grid(row=3, column=0, columnspan=2, sticky="ew", pady=4)

        def submit(event=None):
            self._get_to_quick_window(entry, dialog, feedback)
            return "break"

        def cancel(event=None):
            self._close_quick_window(dialog)
            return "break"

        buttons = dict(activebackground=self.color['secondary'], activeforeground=self.color['on_accent'],
                       padx=12, pady=5, **focus_style)
        confirm = Button(body, text="Consultar", command=submit, bg=self.color['accent'],
                         fg=self.color['on_accent'], **buttons)
        confirm.grid(row=4, column=0, sticky="e", padx=(0, 6))
        dismiss = Button(body, text="Cancelar", command=cancel, bg=self.color['surface'],
                         fg=self.color['text'], **buttons)
        dismiss.grid(row=4, column=1)
        # Handle Return before the native Button class can also invoke a command.
        entry.bind("<Return>", submit)
        confirm.bind("<Return>", submit)
        dismiss.bind("<Return>", cancel)
        dialog.bind("<Escape>", cancel)
        dialog.protocol("WM_DELETE_WINDOW", cancel)

        dialog.update_idletasks()
        feedback.configure(wraplength=entry.winfo_reqwidth() - 4)
        width, height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
        dialog.minsize(width, height)
        left, top, right, bottom, frame_w, frame_h = _dialog_work_area(self.window, dialog)
        width += frame_w
        height += frame_h
        x = self.window.winfo_rootx() + (self.window.winfo_width() - width) // 2
        y = self.window.winfo_rooty() + (self.window.winfo_height() - height) // 2
        x = max(left, min(x, right - width))
        y = max(top, min(y, bottom - height))
        dialog.geometry(f"+{x}+{y}")
        dialog.deiconify()
        entry.focus_set()

    def _get_to_quick_window(self, entry, dialog, feedback):
        if self._closed or dialog is not self.field_toplevel:
            return
        value = entry.get()
        validator = VALIDATORS.get(self.selected_operation)
        if validator is not None:
            try:
                value = validator(value)
            except ValueError as ex:
                self._invalidate_query()
                self.clear("listbox right")
                feedback.config(text=str(ex))
                self._query_status("Entrada inválida.", "warning")
                entry.focus_set()
                return

        if self._query_results is not None and value == self.captured_to_toplevel:
            return
        feedback.config(text="")
        self.captured_to_toplevel = value
        self.clear("entry")
        self.print_entry(f'../{self.selected_operation}>')
        self.print_entry(self.captured_to_toplevel)

        self.clear("listbox right")

        self._start_query(self.api_address, self.captured_to_toplevel)

    def _finish_quick_query(self, dict_opened, error, selection=None):
        # Closing the form invalidates queries; do it before starting display.
        self._close_quick_window()
        if error is not None:
            self.clear("text")
            self.print_text(query_error_message(error))

            self.clear("listbox right")
            self.listbox_right. insert(END, 'Erro de acesso')

        else:
            self._show_result(dict_opened, selection)

    def _cancel_result(self):
        self._result_generation += 1
        self._result_lines = None
        self._result_selection = None
        if self._result_after_id is not None:
            try:
                self.window.after_cancel(self._result_after_id)
            except TclError:
                # Logical cancellation still protects an already dequeued callback.
                pass
            self._result_after_id = None

    def _show_result(self, result, selection=None):
        if self._closed:
            return
        self._cancel_result()
        self.listbox_right.delete(0, END)
        self._result_lines = iter_format_result(result)
        self._result_selection = (self.listbox_left.curselection() if selection is None
                                  else selection)
        empty = result is None or (isinstance(result, (dict, list, str)) and not result)
        final_status = "Nenhum resultado encontrado." if empty else "Consulta concluída."
        self._query_status("Exibindo resultados...", "accent", active=True)
        self._show_result_batch(self._result_generation, final_status)

    def _show_result_batch(self, generation, final_status):
        if (self._closed or generation != self._result_generation
                or self._result_lines is None):
            return
        self._result_after_id = None
        deadline = perf_counter() + self._RESULT_TIME_BUDGET
        for _ in range(self._RESULT_BATCH_SIZE):
            try:
                line = next(self._result_lines)
            except StopIteration:
                self._result_lines = None
                self._result_selection = None
                self._query_status(final_status, "success" if final_status == "Consulta concluída." else "secondary")
                return
            self.listbox_right.insert(END, line)
            # Cooperative budget: an individual line/insertion cannot be preempted.
            if perf_counter() >= deadline:
                break
        self._result_after_id = self.window.after(
            self._RESULT_DELAY_MS, self._show_result_batch, generation, final_status)

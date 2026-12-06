from access.addresses import *
from app.App import *

menus_list = {
    "Bank/Stockbroker": (bank_and_stockbroker, 'Bancos, Corretoras e participantes do pix'),
    "Address/Register": (address_and_register, 'Buscas de informacoes sobre: CEP, CNPJ...'),
    "Meteorology(CPTEC)": (cptec_meteorology, 'Clima em cidades e aeroportos atraves da CPTEC'),
    "Holidays": (holidays, 'Mostra todos os feriados do ano selecionado...'),
    "Vehicles(FIPE)": (fipe_vehicles, 'Preco e informacaoes sobre veiculos pela tabela FIPE'),
    "Books(ISNB)": (isnb_books, 'Informacoes sobre livros atraves da ISNB'),
    "Products(NCM)": (ncm_products, 'Informacoes sobre produtos da NCM'),
    "Taxes": (taxes, 'Taxas oficiais como selic, etc.')
}


# Display labels are independent of the catalog keys and operation names.
category_labels = {
    "Bank/Stockbroker": "Bancos e Pix",
    "Address/Register": "Endereços e CNPJ",
    "Meteorology(CPTEC)": "Meteorologia",
    "Holidays": "Feriados",
    "Vehicles(FIPE)": "Veículos FIPE",
    "Books(ISNB)": "Livros",
    "Products(NCM)": "Produtos NCM",
    "Taxes": "Taxas",
}


def create_menus(self: App):
    if self._closed or self.category_buttons:
        return

    title = Label(self.navigation_frame, text="Categorias", bg=self.color['panel'],
                  fg=self.color['text'], font=fonts['title'], pady=8)
    title.grid(row=0, column=0, sticky="w")
    categories = tuple(menus_list)
    self.navigation_frame.rowconfigure(len(categories) + 1, weight=1)

    for index, category in enumerate(categories):
        button = Button(
            self.navigation_frame, text=category_labels[category],
            command=lambda key=category: _select_menu(self, menus_list[key]),
            font=fonts['controls'], anchor="w", takefocus=1,
            bg=self.color['panel'], fg=self.color['text'],
            highlightbackground=self.color['panel'], highlightcolor=self.color['text'],
            highlightthickness=2, bd=1, relief=FLAT, padx=12, pady=6)
        button.grid(row=index + 1, column=0, sticky="ew", pady=2)
        self.category_buttons[category] = button
        # Avoid the native delayed keyboard invocation overriding a newer choice.
        for sequence in ("<Return>", "<space>", "<<Invoke>>"):
            button.bind(sequence, _activate_category)
        # Tab retains native traversal. Arrow keys only move focus.
        for sequence, target in (
                ("<Up>", categories[(index - 1) % len(categories)]),
                ("<Down>", categories[(index + 1) % len(categories)]),
                ("<Home>", categories[0]), ("<End>", categories[-1])):
            button.bind(sequence, lambda event, key=target: _focus_category(self, key))

    _update_navigation(self)


def _activate_category(event):
    event.widget.invoke()
    return "break"


def _focus_category(self: App, category):
    if not self._closed:
        self.category_buttons[category].focus_set()
    return "break"


def _update_navigation(self: App):
    for category, button in self.category_buttons.items():
        selected = category == self.selected_category
        button.config(
            bg=self.color['accent' if selected else 'panel'],
            fg=self.color['on_accent' if selected else 'text'],
            activebackground=self.color['accent' if selected else 'border'],
            activeforeground=self.color['on_accent' if selected else 'text'],
            relief=SUNKEN if selected else FLAT)


def _select_menu(self: App, tuple_selected: tuple):
    if self._closed:
        return
    category = next((key for key, value in menus_list.items()
                     if value[0] is tuple_selected[0]), None)
    if (category is not None and category == self.selected_category
            and self.dict_selected is tuple_selected[0]):
        return

    self.dict_selected = tuple_selected[0]
    self.selected_category = category

    # Keep the existing invalidation, incremental cancellation and dialog lifecycle.
    self.clear("all")
    _update_navigation(self)

    self.print_text(tuple_selected[1])

    for i in tuple_selected[0]:
        self.listbox_left.insert(END, i)

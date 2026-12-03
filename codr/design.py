"""Shared semantic colors for the Cairo companion and native GTK dialogs."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    background: str
    surface: str
    control: str
    hover: str
    line: str
    text: str = 'f5ede1'
    muted: str = 'b0bcb8'
    accent: str = 'efc18b'
    success: str = 'a4d6b3'
    track: str = '526360'


PALETTES = (
    Palette('151e24', '202c32', '2b3b42', '354850', '52636b'),
    Palette('17221e', '22332b', '30483a', '354f40', '566f5f'),
    Palette('231e29', '322b3b', '443a50', '50425c', '70647b'),
)


def palette(theme):
    return PALETTES[theme % len(PALETTES)]


def dialog_css(theme):
    p = palette(theme)
    return f'''
    .little-coder-dialog {{ background-color: #{p.background}; color: #{p.text}; }}
    .little-coder-dialog label {{ color: #{p.text}; font-family: Cantarell, sans-serif; }}
    .little-coder-dialog .section-title {{ font-size: 19px; font-weight: bold; }}
    .little-coder-dialog .dim-label {{ color: #{p.muted}; opacity: 1; }}
    .little-coder-dialog button {{
        background-image: none; background-color: #{p.control}; color: #{p.text};
        border: 1px solid #{p.line}; border-radius: 7px; padding: 6px 12px;
        box-shadow: none; text-shadow: none; min-height: 22px;
    }}
    .little-coder-dialog button:hover {{ background-color: #{p.hover}; }}
    .little-coder-dialog button:active {{ background-color: #{p.surface}; }}
    .little-coder-dialog button:disabled {{ opacity: 0.55; }}
    .little-coder-dialog button:focus, .little-coder-dialog entry:focus {{
        outline: 2px solid #{p.accent}; outline-offset: -2px;
    }}
    .little-coder-dialog button.suggested-action {{ background-color: #{p.accent}; color: #{p.background}; }}
    .little-coder-dialog button.suggested-action label {{ color: #{p.background}; }}
    .little-coder-dialog notebook > header {{ background-color: #{p.surface}; border-color: #{p.line}; }}
    .little-coder-dialog notebook > header tab:checked {{
        background-color: #{p.control}; box-shadow: inset 0 -2px #{p.accent};
    }}
    .little-coder-dialog notebook, .little-coder-dialog scrolledwindow {{ border-color: #{p.line}; }}
    .little-coder-dialog notebook > stack, .little-coder-dialog viewport {{ background-color: #{p.background}; }}
    .little-coder-dialog spinbutton, .little-coder-dialog entry {{
        background-color: #{p.surface}; color: #{p.text}; border-color: #{p.line};
    }}
    .little-coder-dialog selection {{ background-color: #{p.accent}; color: #{p.background}; }}
    .little-coder-dialog checkbutton check {{
        background-image: none; border-color: #{p.line}; background-color: #{p.control};
    }}
    .little-coder-dialog checkbutton check:checked {{ background-color: #{p.accent}; color: #{p.background}; }}
    .little-coder-dialog radiobutton radio, .little-coder-dialog switch,
    .little-coder-dialog scale trough {{
        background-image: none; background-color: #{p.control}; border-color: #{p.line};
    }}
    .little-coder-dialog radiobutton radio:checked, .little-coder-dialog switch:checked,
    .little-coder-dialog scale highlight {{
        background-image: none; background-color: #{p.accent}; color: #{p.background}; border-color: #{p.accent};
    }}
    .little-coder-dialog scale slider, .little-coder-dialog switch slider {{
        background-image: none; background-color: #{p.text}; border-color: #{p.line}; box-shadow: none;
    }}
    .little-coder-dialog radiobutton:focus, .little-coder-dialog switch:focus,
    .little-coder-dialog scale:focus {{ outline: 2px solid #{p.accent}; outline-offset: 2px; }}
    '''.encode()

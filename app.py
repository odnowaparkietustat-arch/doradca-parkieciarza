import re
import streamlit as st
from datetime import date
import io
import math
import io

try:
    from docx import Document
    from docx.shared import Pt, RGBColor
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    import fpdf
    from fpdf import FPDF
    EXPORTS_READY = True
except ImportError:
    EXPORTS_READY = False
    FPDF = object  # zastępczo – żeby definicja klasy WakolPDF nie przerwała aplikacji, gdy brak bibliotek

# ==========================================
# USTAWIENIA
# ==========================================
# Produkty Mapei i Uzin są w kodzie (katalogi i technologie), ale na razie ukryte w aplikacji.
# Aby przywrócić wybór firmy w formularzu, zmień na: SHOW_OTHER_BRANDS = True
SHOW_OTHER_BRANDS = False

# ==========================================
# PILOTAŻ – PRZYCISK "ZGŁOŚ UWAGĘ"
# ==========================================
# Uwagi trafiają do Formularza Google (a stamtąd do Arkusza Google).
# Wklej poniżej "link do wstępnie wypełnionego formularza" (pre-filled link)
# z Formularza Google – w polu uwagi wpisz w nim słowo TEST.
FEEDBACK_FORM_PREFILLED_LINK = "https://docs.google.com/forms/d/e/1FAIpQLSf2nrK15zk-AfzGM4BEoyk_se2q8lfCvbM5pqwVTXlFbcKEdg/viewform?usp=pp_url&entry.973342829=TEST"

def _feedback_form_target():
    """Z linku pre-filled wyciąga adres wysyłki i numer pola (entry.XXXX)."""
    import urllib.parse
    link = (FEEDBACK_FORM_PREFILLED_LINK or "").strip()
    if not link:
        return None, None
    parsed = urllib.parse.urlparse(link)
    entry = next((k for k in urllib.parse.parse_qs(parsed.query) if k.startswith("entry.")), None)
    url = urllib.parse.urlunparse(parsed._replace(query="")).replace("/viewform", "/formResponse")
    return url, entry

# --- KOTWICE: przewijanie z komunikatu błędu do pola, które trzeba uzupełnić ---
_KOTWICE_W_PRZEBIEGU = []

def _kotwica(nazwa):
    """Niewidoczny znacznik nad polem – cel linku „👉 pokaż” w komunikacie błędu."""
    styl = _CSS_KOTWIC if not _KOTWICE_W_PRZEBIEGU else ""
    _KOTWICE_W_PRZEBIEGU.append(nazwa)
    st.markdown(styl + f'<div class="kotwica-pola" id="cel-{nazwa}"></div>', unsafe_allow_html=True)

_CSS_KOTWIC = """<style>
.kotwica-pola { height: 0; scroll-margin-top: 110px; }
div[data-testid="stElementContainer"]:has(.kotwica-pola) { margin-bottom: -1rem; }
a.pokaz-pole { display:inline-block; margin-top:4px; padding:8px 16px; border-radius:8px;
  background:#d62828; color:#fff !important; font-weight:700; text-decoration:none !important; }
a.pokaz-pole:hover { background:#a91d1d; }
</style>"""

_KOLEJNOSC_PRZEWIJANIA = ["input_substrate", "substrate_stable", "jastrych_moisture_val", "podklad_moisture_radio",
    "moisture_val", "masa_moisture_radio", "em_test_val", "emissions_test_val", "needs_lev_radio", "already_lev_radio",
    "lvt_already_lev", "lvt_lev_thick", "dry_res_thick", "lev_thick_other", "already_lev_moisture",
    "whole_rp", "whole_fl", "strength_val_slider", "input_klej_typ"]

def _cel_bledu(komunikat, pola):
    """Wybiera pole, do którego przewinąć: najpierw podświetlone pola, potem domysł z treści komunikatu."""
    kandydaci = [k for k in _KOLEJNOSC_PRZEWIJANIA if k in (pola or set())]
    t = komunikat or ""
    if "4b" in t: kandydaci.append("whole_fl")
    if "4aa" in t or "płytą RP" in t or "płytą poliestrową/RP" in t: kandydaci.append("whole_rp")
    if "rodzaj kleju" in t.lower(): kandydaci.append("input_klej_typ")
    if "Punkt 4" in t or "punkt 4" in t:
        kandydaci += ["needs_lev_radio", "already_lev_radio", "lvt_already_lev", "lvt_lev_thick", "dry_res_thick", "lev_thick_other"]
    if "11" in t and ("Testy mechaniczne" in t or "Wytrzymałość" in t): kandydaci.append("strength_val_slider")
    if "wilgotno" in t.lower(): kandydaci += ["jastrych_moisture_val", "moisture_val", "masa_moisture_radio", "podklad_moisture_radio"]
    for k in kandydaci:
        if k in _KOTWICE_W_PRZEBIEGU:
            return k
    return None

_WZOR_PUNKTU = re.compile(r'((?:[Pp]unkt(?:cie)?|pytaniu|sekcji)\s+["„]?\d+[a-z]*(?:/\d*[a-z]+)?)')

def pokaz_blad_z_przewijaniem(miejsce, komunikat, pola):
    cel = _cel_bledu(komunikat, pola)
    with miejsce.container():
        if cel:
            # pierwsze odwołanie do punktu (np. „Punkt 4/4a”) staje się podświetlonym linkiem
            komunikat = _WZOR_PUNKTU.sub(lambda m: f"[**{m.group(1)} 👉 pokaż**](#cel-{cel})", komunikat, count=1)
        st.error(komunikat)
        if cel:
            st.markdown(f'<a class="pokaz-pole" href="#cel-{cel}">👉 Pokaż miejsce do uzupełnienia</a>', unsafe_allow_html=True)

def render_zglos_uwage():
    """Proste okienko: tester wpisuje uwagę, aplikacja zapisuje ją w Formularzu Google."""
    import urllib.parse, urllib.request
    from datetime import datetime
    with st.popover("💬 Zgłoś uwagę", use_container_width=True):
        if st.session_state.pop("fb_wyslano", False):
            st.success("Dziękujemy! Uwaga została zapisana.")
        with st.form("form_zglos_uwage", clear_on_submit=True):
            fb_opis = st.text_area("Twoja uwaga:", placeholder="Napisz, o co chodzi – co działa dobrze, co poprawić...", height=150, key="fb_opis")
            wyslij = st.form_submit_button("Wyślij", type="primary", use_container_width=True)
        if wyslij:
            tresc = (fb_opis or "").strip()
            if not tresc:
                st.warning("Wpisz treść uwagi.")
                return
            ss = st.session_state
            info = [f"Autor protokołu: {ss.get('input_autor', '-')}"]
            for etykieta, klucz in [("Okładzina", "input_flooring_type"), ("Klej", "input_klej_typ")]:
                if ss.get(klucz):
                    info.append(f"{etykieta}: {ss.get(klucz)}")
            try:
                sub = ss.substrates[ss.active_sub_idx]
                info.append(f"Podłoże: {ss.get('input_substrate_' + str(sub['id']), sub.get('substrate_type', ''))}")
            except Exception:
                pass
            pelny = f"{tresc}\n\n[{' | '.join(info)}]"
            url, entry = _feedback_form_target()
            if not url or not entry:
                st.error("Zapisywanie uwag nie jest jeszcze skonfigurowane. Skopiuj tekst poniżej i wyślij go opiekunowi aplikacji.")
                st.code(pelny, language=None)
                return
            try:
                dane = urllib.parse.urlencode({entry: pelny}).encode("utf-8")
                req = urllib.request.Request(url, data=dane, headers={"User-Agent": "Mozilla/5.0"})
                urllib.request.urlopen(req, timeout=10)
                st.session_state["fb_wyslano"] = True
                st.rerun()
            except Exception:
                st.error("Nie udało się zapisać uwagi (brak połączenia?). Skopiuj tekst poniżej i wyślij go opiekunowi aplikacji.")
                st.code(pelny, language=None)

# ==========================================
# 1. KONFIGURACJA STRONY I WSPÓLNE FUNKCJE
# ==========================================
if st.runtime.exists():
    st.set_page_config(page_title="WAKOL Doradca Technologiczny", layout="wide")

if st.runtime.exists():
    import streamlit.components.v1 as components
    components.html("""
<script>
const doc = window.parent.document;
const parentWin = window.parent;

function getFocusableElements() {
    const container = doc.querySelector('.block-container') || doc.body;
    const candidates = Array.from(container.querySelectorAll(
        'input, select, textarea, button, div[role="combobox"], [tabindex="0"]'
    ));
    
    return candidates.filter((el) => {
        if (el.disabled) return false;
        if (el.getAttribute('tabindex') === '-1') return false;
        if (el.tagName === 'BUTTON') return false;
        
        const style = parentWin.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
        
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return false;
        
        if (el.tagName === 'DIV' && el.getAttribute('role') !== 'combobox' && el.getAttribute('tabindex') !== '0') return false;
        
        if (el.tagName === 'INPUT' && el.type === 'radio') {
            const name = el.name;
            const group = container.querySelectorAll(`input[type="radio"][name="${name}"]`);
            const checked = Array.from(group).find(r => r.checked);
            if (checked) {
                return el === checked;
            } else {
                return el === group[0];
            }
        }
        
        return true;
    });
}

function setupInputs() {
    const allInputs = doc.querySelectorAll('input[data-testid="stTextInput-input"], input[data-testid="stNumberInput-input"], input[type="text"], input[type="number"]');
    const uniqueInputs = Array.from(new Set(allInputs));
    
    uniqueInputs.forEach((input) => {
        if (input.dataset.fleeceSetup) return;
        input.dataset.fleeceSetup = "true";
        
        // Zaznaczenie tekstu przy skupieniu (pozwala na natychmiastowe nadpisanie bez usuwania)
        input.addEventListener('focus', () => {
            try {
                input.select();
            } catch (e) {
                // bezpieczny fallback
            }
        });
    });
}

// Function to check and restore pending focus across Streamlit reruns
function checkPendingFocus() {
    let pendingFocusIndex = sessionStorage.getItem('pendingFocusIndex');
    if (pendingFocusIndex !== null) {
        const list = getFocusableElements();
        const idx = parseInt(pendingFocusIndex, 10);
        let attempts = parseInt(sessionStorage.getItem('focusAttempts') || '0', 10);
        
        if (idx >= 0 && idx < list.length) {
            const el = list[idx];
            try {
                el.focus();
                if (el.tagName === 'INPUT' && (el.type === 'text' || el.type === 'number')) {
                    el.select();
                }
            } catch (err) {}
            
            if (doc.activeElement === el || attempts > 15) {
                sessionStorage.removeItem('pendingFocusIndex');
                sessionStorage.removeItem('focusAttempts');
            } else {
                sessionStorage.setItem('focusAttempts', String(attempts + 1));
            }
        } else {
            if (attempts > 15) {
                sessionStorage.removeItem('pendingFocusIndex');
                sessionStorage.removeItem('focusAttempts');
            } else {
                sessionStorage.setItem('focusAttempts', String(attempts + 1));
            }
        }
    }
}

// Global Enter key handler for forms navigation
if (!parentWin.enterNavigationSetup) {
    parentWin.enterNavigationSetup = true;
    doc.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            const currentEl = doc.activeElement;
            if (!currentEl) return;
            
            // Skip buttons, textareas, and open dropdowns
            if (currentEl.tagName === 'BUTTON') return;
            if (currentEl.tagName === 'TEXTAREA') return;
            if (doc.querySelector('[data-baseweb="popover"], [data-testid="stVirtualDropdown"]')) return;
            
            const listBefore = getFocusableElements();
            const idxBefore = listBefore.indexOf(currentEl);
            
            if (idxBefore !== -1) {
                e.preventDefault();
                e.stopPropagation();
                
                const nextIdx = idxBefore + 1;
                if (nextIdx < listBefore.length) {
                    sessionStorage.setItem('pendingFocusIndex', String(nextIdx));
                    sessionStorage.setItem('focusAttempts', '0');
                }
                
                if (typeof currentEl.blur === 'function') {
                    currentEl.blur(); // Force streamlit state save
                }
            }
        }
    }, true); // useCapture = true
}

// Run configuration loop and check pending focus every 100ms for responsiveness
setInterval(() => {
    setupInputs();
    checkPendingFocus();
}, 100);

let activeValueElement = null;
let originalValueText = "";

// Zapisujemy oryginalną wartość przy kliknięciu w selectbox
doc.addEventListener('mousedown', (e) => {
    const selectContainer = e.target.closest('div[data-baseweb="select"]');
    if (selectContainer) {
        const divs = Array.from(selectContainer.querySelectorAll('div'));
        // Szukamy najgłębszego diva z tekstem (który reprezentuje wybraną opcję)
        const textDiv = divs.find(d => d.children.length === 0 && d.textContent.trim().length > 0);
        if (textDiv) {
            activeValueElement = textDiv;
            originalValueText = textDiv.textContent.trim();
        }
    }
}, true);

// Podmieniamy tekst w selectboxie przy najechaniu na opcję w dropdownie
doc.addEventListener('mouseover', (e) => {
    const option = e.target.closest('[role="option"], [data-baseweb="option"]');
    if (option && activeValueElement) {
        const hoveredText = option.textContent.trim();
        activeValueElement.textContent = hoveredText;
    }
}, true);

// Przywracamy oryginalną wartość, jeśli kursor zjechał z opcji
doc.addEventListener('mouseout', (e) => {
    const option = e.target.closest('[role="option"], [data-baseweb="option"]');
    if (option && activeValueElement) {
        const related = e.relatedTarget;
        if (!related || !related.closest('[role="option"], [data-baseweb="option"]')) {
            activeValueElement.textContent = originalValueText;
        }
    }
}, true);

// Przywracamy przy kliknięciu poza selectbox / dropdown lub przy wyborze opcji
doc.addEventListener('click', (e) => {
    const selectContainer = e.target.closest('div[data-baseweb="select"]');
    const popover = e.target.closest('[data-testid="stVirtualDropdown"], [data-baseweb="popover"]');
    const option = e.target.closest('[role="option"], [data-baseweb="option"]');
    
    if (option) {
        // Użytkownik wybrał nową opcję - akceptujemy ją
        activeValueElement = null;
    } else if (!selectContainer && !popover) {
        // Kliknięcie poza - przywracamy oryginalny tekst
        if (activeValueElement) {
            activeValueElement.textContent = originalValueText;
            activeValueElement = null;
        }
    } else if (selectContainer && !popover) {
        // Kliknięcie w selectbox (zamknięcie dropdowna bez wyboru)
        if (activeValueElement) {
            activeValueElement.textContent = originalValueText;
            activeValueElement = null;
        }
    }
}, true);

// Przywracamy przy wciśnięciu Escape
doc.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && activeValueElement) {
        activeValueElement.textContent = originalValueText;
        activeValueElement = null;
    }
}, true);

// Akceptujemy przy wciśnięciu Enter (wybór z klawiatury)
doc.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && activeValueElement) {
        activeValueElement = null;
    }
}, true);

// Obsługa nawigacji strzałkami na klawiaturze w selectboxie
doc.addEventListener('keydown', (e) => {
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && activeValueElement) {
        setTimeout(() => {
            const selectContainer = doc.querySelector('div[data-baseweb="select"]');
            if (!selectContainer) return;
            const dropdown = doc.querySelector('[data-testid="stVirtualDropdown"], [data-baseweb="popover"]');
            if (!dropdown) return;
            
            let activeOption = dropdown.querySelector('[aria-selected="true"]');
            if (!activeOption) {
                const combobox = selectContainer.querySelector('[role="combobox"]');
                if (combobox) {
                    const activeId = combobox.getAttribute('aria-activedescendant');
                    if (activeId) {
                        activeOption = dropdown.querySelector(`#${activeId}`);
                    }
                }
            }
            
            if (activeOption) {
                const activeText = activeOption.textContent.trim();
                activeValueElement.textContent = activeText;
                activeOption.scrollIntoView({ block: 'nearest', behavior: 'auto' });
            }
        }, 10);
    }
}, true);
</script>
    """, height=0, width=0)

def format_special_report_statements(text: str) -> str:
    import re
    # Correct the typo "to" -> "do" if any, preserving first character case
    def typo_sub(m):
        first_char = m.group(0)[0]
        word = "Doprowadzenie" if first_char.isupper() else "doprowadzenie"
        return f"{word} do normatywnego"
    text = re.sub(r"doprowadzenie\s+to\s+normatywnego", typo_sub, text, flags=re.IGNORECASE)
    
    pattern_moisture = re.compile(r"doprowadzeni[aeu]\s+do\s+normatywnego\s+poziomu\s+wilgoci", re.IGNORECASE)
    pattern_szlif = re.compile(r"\bszlif", re.IGNORECASE)
    
    if pattern_moisture.search(text) or pattern_szlif.search(text):
        prefix = ""
        body = text
        if text.startswith("* "):
            prefix = "* "
            body = text[2:]
        elif text.startswith("- "):
            prefix = "- "
            body = text[2:]
        
        body_cleaned = body.replace("**", "").strip()
        if pattern_moisture.search(text):
            if body_cleaned.endswith("."):
                body_cleaned = body_cleaned[:-1]
            if not body_cleaned.endswith("!"):
                body_cleaned += "!"
            
        return f"{prefix}**{body_cleaned}**"
    return text


def info_bulb(key: str, title: str, description: str, image_path = None, help_tooltip: str = "Kliknij, aby wyświetlić informacje edukacyjne", tab_names = None):
    """
    Renders an info bulb icon '💡' as a Streamlit popover.
    When clicked, it displays an overlay with the title, description, and an optional image (or multiple images).
    """
    # Inject CSS to make the popover body wider for the side-by-side layout
    st.markdown(
        """
        <style>
        /* Komputer: szerokie okienko, zdjęcie obok tekstu */
        @media (min-width: 768px) {
            div[data-testid="stPopoverBody"] {
                min-width: 580px !important;
                max-width: 750px !important;
            }
        }
        /* Telefon: okienko mieści się w ekranie, najpierw tekst, potem mniejsze zdjęcie */
        @media (max-width: 767px) {
            div[data-testid="stPopoverBody"] {
                min-width: 0 !important;
                max-width: 94vw !important;
            }
            div[data-testid="stPopoverBody"] div[data-testid="stHorizontalBlock"] {
                flex-direction: column-reverse !important;
            }
            div[data-testid="stPopoverBody"] img {
                max-height: 32vh !important;
                width: auto !important;
                max-width: 100% !important;
                object-fit: contain !important;
                margin: 0 auto !important;
                display: block !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True
    )
    
    with st.popover("💡", help=help_tooltip):
        st.markdown(f"#### {title}")
        if image_path:
            import os
            
            # image_path can be a string or a list of strings
            image_paths = [image_path] if isinstance(image_path, str) else image_path
            
            script_dir = os.path.dirname(os.path.abspath(__file__))

            def _find_image(name):
                # 1) obok pliku aplikacji, 2) w podfolderach (bez względu na wielkość liter)
                direct = os.path.join(script_dir, name)
                if os.path.exists(direct):
                    return direct
                target = os.path.basename(name).lower()
                for root, dirs, files in os.walk(script_dir):
                    dirs[:] = [d for d in dirs if not d.startswith(".")]
                    for f in files:
                        if f.lower() == target:
                            return os.path.join(root, f)
                return None

            resolved_paths = []
            found = []  # (ścieżka, nazwa zakładki)
            for i, path in enumerate(image_paths):
                label = tab_names[i] if (tab_names and len(tab_names) == len(image_paths)) else None
                if path.startswith("http") or path.startswith("data:") or os.path.isabs(path):
                    resolved_paths.append(path)
                    if path.startswith("http") or path.startswith("data:") or os.path.exists(path):
                        found.append((path, label))
                else:
                    resolved_paths.append(os.path.join(script_dir, path))
                    hit = _find_image(path)
                    if hit:
                        found.append((hit, label))

            existing_paths = [p for p, _ in found]
            
            def render_image_and_text(p):
                col1, col2 = st.columns([1.1, 1.9])
                with col1:
                    try:
                        st.image(p, use_container_width=True)
                        st.caption("💡 Najedź i kliknij ikonę ⤢ w rogu zdjęcia, aby powiększyć.")
                    except Exception as e:
                        st.warning("Nie można załadować zdjęcia")
                with col2:
                    st.markdown(description)
            
            if len(existing_paths) == 1:
                render_image_and_text(existing_paths[0])
            elif len(existing_paths) > 1:
                labels = [lab if lab else f"Zdjęcie {i+1}" for i, (_, lab) in enumerate(found)]
                tabs = st.tabs(labels)
                for i, tab in enumerate(tabs):
                    with tab:
                        render_image_and_text(existing_paths[i])
            else:
                st.markdown(description)
                if resolved_paths:
                    st.info(f"📸 [Zdjęcia zostaną dodane: {', '.join(os.path.basename(p) for p in resolved_paths)}]")
        else:
            st.markdown(description)


_GRUNTY = ('PU 280', 'PU 235', 'PS 275', 'PS 205', 'D 3004', 'D 3045', 'D 3055', 'D 3080')
_ZDANIE_KLEJENIA = "Klejenie okładziny należy przeprowadzić przy użyciu"

class ReportBuilder:
    def __init__(self):
        self.md_lines = []
        self.grunt_w_sekcji = False  # czy w bieżących zaleceniach zastosowano grunt

    def _dopisz(self, text):
        text = str(text)
        if "II. Zalecenia" in text:
            self.grunt_w_sekcji = False
        elif not self.grunt_w_sekcji and _ZDANIE_KLEJENIA in text:
            text = text.replace(_ZDANIE_KLEJENIA, "Klejenie okładziny należy przeprowadzić bezpośrednio, bez gruntowania, przy użyciu")
        self.md_lines.append(format_special_report_statements(text))

    def write(self, text):
        self._dopisz(text)
        
    def markdown(self, text):
        self._dopisz(text)
        
    def error(self, text):
        st.error(text)
        
    def get_markdown(self):
        return "\n\n".join(self.md_lines)


# --- LINKI DO KART TECHNICZNYCH WAKOL (tylko protokół wyświetlany online) ---
_WAKOL_URL = "https://www.wakol.com/pl/PM/Program-produkcji/"
WAKOL_KARTY_TECHNICZNE = {
    "PU 280": "Przygotowanie/WAKOL-PU-280",
    "PU 235": "Przygotowanie/WAKOL-PU-235",
    "PS 275": "Przygotowanie/WAKOL-PS-275",
    "PS 205": "Przygotowanie/WAKOL-PS-205",
    "D 3004": "Przygotowanie/WAKOL-D-3004",
    "D 3045": "Przygotowanie/WAKOL-D-3045",
    "D 3055": "Przygotowanie/WAKOL-D-3055",
    "D 3080": "Przygotowanie/WAKOL-D-3080",
    "D 3060": "Wyrownanie-podloza/WAKOL-D-3060",
    "Z 625": "Wyrownanie-podloza/WAKOL-Z-625",
    "Z 635": "Wyrownanie-podloza/WAKOL-Z-635",
    "Z 645": "Wyrownanie-podloza/WAKOL-Z-645",
    "Z 675": "Wyrownanie-podloza/WAKOL-Z-675",
    "PU 225": "Klejenie-parkietu-korka/WAKOL-PU-225",
    "MS 230": "Klejenie-parkietu-korka/WAKOL-MS-230",
    "MS 260": "Klejenie-parkietu-korka/WAKOL-MS-260",
    "MS 552": "Klejenie-wykladziny-elastyczne/WAKOL-MS-552",
    "D 3318": "Klejenie-wykladziny-elastyczne/WAKOL-D-3318",
    "D 3307": "Klejenie-wykladziny-elastyczne/WAKOL-D-3307",
    "D 3308": "Klejenie-linoleum-wykladzin-tekstylnych/WAKOL-D-3308",
    "AR 150": "Podklady-maty-plyty/WAKOL-AR-150",
    "EM 140": "Podklady-maty-plyty/WAKOL-EM-140",
    "TS 102": "Podklady-maty-plyty/WAKOL-TS-102",
    "RP 104": "Podklady-maty-plyty/WAKOL-RP-104",
    "RP 704": "Podklady-maty-plyty/WAKOL-RP-704",
}

def podlinkuj_produkty_wakol(md):
    """Zamienia nazwy produktów WAKOL na linki do ich stron z kartą techniczną.
    Używane tylko przy wyświetlaniu protokołu w aplikacji – PDF i Word zostają bez zmian."""
    import re
    kody = sorted(WAKOL_KARTY_TECHNICZNE, key=len, reverse=True)
    wzorzec = re.compile(r"(?<!\[)\bWAKOL\s+(" + "|".join(re.escape(k).replace(r"\ ", r"\s*") for k in kody) + r")(?!\d)")
    def zamien(m):
        kod = re.sub(r"\s+", " ", m.group(1)).strip()
        if " " not in kod:
            kod = re.sub(r"^([A-Z]+)(\d)", r"\1 \2", kod)
        url = WAKOL_KARTY_TECHNICZNE.get(kod)
        if not url:
            return m.group(0)
        return f"[{m.group(0)}]({_WAKOL_URL}{url})"
    return wzorzec.sub(zamien, md)

# --- STAŁE TECHNOLOGICZNE (OPISY PRODUKTÓW) ---
FULL_PS275 = "* Zalecamy aplikację gruntówki wzmacniającej **WAKOL PS 275** w dwóch warstwach – grubym wałkiem sznurkowym, zużycie w sumie **ok. 700 g/m²**. Każda z warstw po **350 g/m²**, aplikowane po sobie w odstępie jednej godziny. Aplikując gruntówkę **WAKOL PS 275**, należy zwrócić uwagę, aby dobrze wchłaniała się w podłoże i unikać powstawania kałuż na powierzchni jastrychu. Po nałożeniu drugiej warstwy gruntówki w razie potrzeby wykonać posypkę z piasku kwarcowego. **Po 7 dniach schnięcia** powierzchnię należy **przeszlifować papierem o gradacji 24–40**, usuwając przyklejony do powierzchni piasek kwarcowy i dokładnie odkurzyć."
FULL_PU235_1W = "* Zalecamy wykonanie gruntowania wzmacniającego poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **WAKOL PU 235**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie **ok. 150 g/m²**. **Czas schnięcia – 4-6 godzin**."
FULL_PU235_BARRIER = "* Zalecamy wykonanie **bariery przeciwwilgociowej** poprzez dwukrotne zagruntowanie gruntówką wzmacniającą **WAKOL PU 235**. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **ok. 150 g/m²**. **Czas schnięcia – 4-6 godzin**. 2. warstwa: zużycie **ok. 100 g/m²**. **Czas schnięcia – 4-6 godzin**. **Czas klejenia 72 godziny od zagruntowania**."
FULL_PU280_1W = "* Zalecamy wykonanie gruntowania wzmacniającego poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **WAKOL PU 280**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie **ok. 150 g/m²**. **Czas schnięcia – jedna godzina**."
FULL_PU280_BARRIER = "* Z uwagi na podwyższoną wilgotność zalecamy stworzenie **bariery przeciwwilgociowej** poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **WAKOL PU 280**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **150 g/m²**. **Czas schnięcia – jedna godzina**. 2. warstwa **100 g/m²** - **czas schnięcia – jedna godzina**. **Czas do klejenia: 72 godziny od zagruntowania**."
FULL_PU280_BARRIER_PLYTA = "* Z uwagi na funkcję i grubość płyty fundamentowej zalecamy stworzenie **bariery przeciwwilgociowej** poprzez zagruntowanie powierzchni podłoża gruntówką poliuretanową **WAKOL PU 280**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **150 g/m²**. **Czas schnięcia – jedna godzina**. 2. warstwa **100 g/m²** - **czas schnięcia – jedna godzina**. **Czas do klejenia: 72 godziny od zagruntowania**."
FULL_D3004 = "* Zagruntować podłoże koncentratem gruntówki dyspersyjnej **WAKOL D 3004**. Proporcje mieszania: 1 część **WAKOL D 3004** + 1 część wody. **Czas schnięcia**: na jastrychach cementowych i betonie po optycznym wyschnięciu **ok. 30 min**. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: **ok. 75 g/m²** koncentratu."
FULL_Z625 = "* Wylać masę wyrównawczą **WAKOL Z 625** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji 6,00 – 6,25 litrów wody na 25 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,5 kg/m²/mm. Możliwość chodzenia po 2 godzinach. Możliwość klejenia podłóg drewnianych przy warstwie do 5 mm – po 6 godzinach, przy warstwie do 10 mm – po 12 godzinach, przy warstwie do 30 mm – po 24 godzinach."
FULL_Z675 = "* Wylać masę wyrównawczą **WAKOL Z 675** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji ok. 6,0 – 6,5 litrów wody na 25 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,5 kg/m²/mm. Możliwość chodzenia po 3 godzinach. Możliwość klejenia okładzin przy warstwie do 2 mm – po 24 godzinach, przy warstwie do 5 mm – po 48 godzinach, przy warstwie do 10 mm – po 72 godzinach."
FULL_Z635 = "* Wylać masę wyrównawczą **WAKOL Z 635** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji ok. 6,25 litrów wody na 25 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,5 kg/m²/mm. Możliwość chodzenia po 2,5 godzinach. Możliwość klejenia podłóg drewnianych przy warstwie do 5 mm – po 24 godzinach, przy warstwie do 10 mm – po 72 godzinach."
FULL_D3055 = "* Zalecamy zagruntowanie całej powierzchni jastrychu gruntówką dyspersyjną **WAKOL D 3055** - aplikacja wałkiem **ok. 150 g/m²**. **Czas schnięcia ok. 30 min**."
FULL_D3080 = "* Z uwagi na podwyższoną wilgotność zalecamy stworzenie **bariery przeciwwilgociowej** poprzez dwukrotne zagruntowanie powierzchni jastrychu cementowego gruntówką dyspersyjną **WAKOL D 3080**. Aplikować za pomocą wałka, unikając powstawania kałuż. Pierwsza warstwa (rozcieńczona z wodą 1:1): zużycie ok. **60–75 g/m²** koncentratu, czas schnięcia min. **30 minut**. Druga warstwa (nierozcieńczona): zużycie ok. **100–120 g/m²**, czas schnięcia min. **2 godziny**. Wylewanie jastrychu wyrównawczego (masy samopoziomującej) należy przeprowadzić w ciągu 72 godzin od wyschnięcia drugiej warstwy. Bezpośrednie klejenie okładziny do gruntu WAKOL D 3080 jest niedozwolone."
FULL_D3045 = "* Następnie należy zaaplikować specjalistyczny mostek sczepny za pomocą produktu **WAKOL D 3045**. Aplikować równomiernie za pomocą wałka. Zużycie wynosi **ok. 150 g/m²**. **Czas schnięcia 1 godzina**."
FULL_EM140 = "* Na zagruntowaną i wyschniętą powierzchnię przykleić matę flizelinową **WAKOL EM 140** przy użyciu kleju poliuretanowego (szpachla B11, zużycie: 1250 g/m²). Matę dociskać równomiernie wałkiem do podłoża. Montaż okładziny można rozpocząć w momencie, gdy mata jest stabilnie związana z podkładem."
FULL_TS102 = "* Na zagruntowaną i wyschniętą powierzchnię przykleić matę gumowo-korkową **WAKOL TS 102** przy użyciu kleju poliuretanowego (szpachla B11, zużycie: 1250 g/m²). Matę dociskać równomiernie wałkiem do podłoża. Montaż okładziny można rozpocząć w momencie, gdy mata jest stabilnie związana z podkładem."

def _logo_naglowka():
    """Logo z pliku w repozytorium (to samo co w Word/PDF), osadzone w stronie – bez zależności od wakol.com."""
    import os, base64
    for sciezka in [os.path.join(os.path.dirname(os.path.abspath(__file__)), 'loba_wakol_logo.png'), 'loba_wakol_logo.png']:
        if os.path.exists(sciezka):
            with open(sciezka, 'rb') as f:
                return "data:image/png;base64," + base64.b64encode(f.read()).decode()
    return None

def insert_header():
    logo_wakol = _logo_naglowka()
    logo_html = f'<img src="{logo_wakol}" style="width:220px; max-width:100%; height:auto;">' if logo_wakol else '<div style="font-size:22px; font-weight:bold; color:#005293;">Loba-Wakol</div>'
    st.markdown(f"""
    <div style="display: flex; justify-content: space-between; align-items: center; background-color: #f8f9fa; padding: 20px; border-radius: 10px; border: 1px solid #dee2e6;">
        <div style="flex: 1;">{logo_html}
            <div style="margin-top: 15px; font-size: 11px; color: #555; line-height: 1.4;">
                <b>Loba-Wakol Polska Sp. z o.o.</b><br>ul. Sławęcińska 16, Macierzysz | 05-850 Ożarów Mazowiecki<br>tel.: +48 22 436 24 20 | biuro@loba-wakol.pl
            </div>
        </div>
        <div style="flex: 1; text-align: right;">
            <div style="font-size: 18px; font-weight: bold; color: #000; margin-bottom: 5px;">PROTOKÓŁ TECHNICZNY</div>
            <div style="font-size: 14px; color: #333;">Anspruch verbindet</div>
        </div>
    </div><br>
    """, unsafe_allow_html=True)

# ==========================================
# 2. LOGIKA DLA POSZCZEGÓLNYCH OKŁADZIN
# ==========================================

def render_wspolne_dane_optyczne(dane, rep):
    age_txt = f" w wieku {dane['substrate_age_val']} miesięcy" if dane['substrate_age_val'] else ""
    heat_txt = f" Została zainstalowana {dane['heating_info']}." if dane['heating_exists'] == "TAK" else " Brak instalacji ogrzewania podłogowego."
    if dane['heating_exists'] == "TAK" and dane.get('h_type') != "bruzdowane" and dane.get('heating_curing_done') != "NIE DOTYCZY":
        curing_txt = " Został przeprowadzony pełen proces wygrzewania zgodnie z protokołem." if dane.get('heating_curing_done') == "TAK" else " Nie został przeprowadzony pełen proces wygrzewania podłoża."
    else:
        curing_txt = ""
    klaw_m = dane.get('klaw_meters') or 0
    pek_m = dane.get('pek_meters') or 0
    if dane['dilatations_obw_ok'] == "TAK" and dane['cracks_klaw'] == "NIE":
        dil_txt = " Dylatacje zostały zachowane prawidłowo."
        klaw_txt = ""
    else:
        dil_txt = " Dylatacje obwodowe zostały zachowane prawidłowo." if dane['dilatations_obw_ok'] == "TAK" else " **Dylatacje obwodowe nie zostały zachowane prawidłowo.**"
        klaw_txt = f" **Zaobserwowano {klaw_m} metrów bieżących dylatacji pozornych wymagających zespolenia.**" if dane['cracks_klaw'] == "TAK" else ""
    pek_txt = f" **Stwierdzono obecność pęknięć wymagających zespolenia ({pek_m} mb).**" if dane['cracks_pek'] == "TAK" else ""
    holes_txt = f" **Zlokalizowano ubytki wymagające wypełnienia masą naprawczą{dane['hole_details']}.**" if dane['holes'] == "TAK" else ""
    demolition_txt = " **Podłoże wymaga demontażu przed przystąpieniem do dalszych prac.**" if dane.get('requires_demolition') else ""
    if dane['needs_levelling'] == "TAK":
        if dane.get('leveling_thickness'):
            level_txt = f" **Podłoże wymaga wyrównania masą wyrównawczą o planowanej grubości {dane['leveling_thickness']} milimetrów.**"
        else:
            level_txt = " **Podłoże wymaga wyrównania masą wyrównawczą.**"
    else:
        level_txt = ""
    
    # Dodatkowe informacje zaznaczone w wywiadzie
    local_leveling_val = dane.get('local_leveling_kg')
    if dane.get('local_leveling') == "TAK":
        if local_leveling_val:
            local_level_txt = f" **Podłoże wymaga miejscowego wyrównania masą szpachlową ({local_leveling_val} kg).**"
        else:
            local_level_txt = " **Podłoże wymaga miejscowego wyrównania masą szpachlową.**"
    else:
        local_level_txt = ""
        
    flooring_genitive = {
        "deska warstwowa": "deski warstwowej",
        "lity parkiet": "parkietu litego",
        "mozaika drewniana": "mozaiki",
        "deska lita": "deski litej",
        "podłoga laminowana": "podłogi laminowanej",
        "lvt cienkie": "paneli LVT",
        "lvt grube z twardym rdzeniem": "paneli LVT",
        "pcv w rolce": "wykładziny PCV",
        "wykładzina dywanowa": "wykładziny dywanowej"
    }
    f_gen = flooring_genitive.get(dane.get('flooring_type'), "okładzin")
    wakol_suffix = f", ponieważ tak wynika z opracowania firmy WAKOL dotyczącego montażu {f_gen} na suchym jastrychu."

    if dane.get('whole_fleece') == "TAK":
        if dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)":
            whole_fleece_txt = f" **Całość podłoża wymaga uzbrojenia matą flizelinową{wakol_suffix}**"
        else:
            whole_fleece_txt = " **Całość podłoża wymaga uzbrojenia matą flizelinową.**"
    else:
        whole_fleece_txt = ""
        
    whole_rp_txt = ""
    if dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('flooring_type') == "deska lita":
        whole_rp_txt = f" **Całość podłoża wymaga uzbrojenia płytą RP{wakol_suffix}**"
        
    if dane.get('local_fleece') == "TAK":
        lf_m2 = dane.get('local_fleece_m2') or 0
        reason_f = dane.get('local_fleece_reason', '')
        reason_f_str = f" z powodu: **{reason_f}**" if reason_f else ""
        local_fleece_txt = f" **Podłoże wymaga miejscowego uzbrojenia matą flizelinową w ilości {lf_m2} m²{reason_f_str}.**"
    else:
        local_fleece_txt = ""
        
    residues_txt = " **Na podłożu występują pozostałości starych spoin klejowych.**" if dane.get('has_adhesive_residues') else ""
    
    strength_neuter_labels = {
        1: "bardzo słabe",
        2: "słabe",
        3: "umiarkowanie słabe",
        4: "umiarkowanie mocne",
        5: "mocne"
    }
    ocena_tekst = strength_neuter_labels.get(dane.get('strength_val', 3), "umiarkowanie słabe")
    
    already_levelled_txt = ""
    if dane.get('already_levelled') == "TAK":
        already_levelled_txt = f" **Podłoże zostało już wyrównane (ocena podłoża: {ocena_tekst}).**"
        if dane.get('masa_class') == "C20" and dane['flooring_type'] in ["lvt cienkie", "pcv w rolce", "wykładzina dywanowa"]:
            already_levelled_txt += " **Klasa wytrzymałości masy jest właściwa do zastosowania w użytku mieszkaniowym.**"

    if dane.get('ventilation_type'):
        vent_txt = f" Rodzaj zastosowanej wentylacji: wentylacja {dane['ventilation_type'].lower()}."
    else:
        vent_txt = ""
    evenness_txt = " Nie badano równości podłoża." if dane['needs_levelling'] == "NIE" else ""
    info_clean = dane.get('dodatkowe_informacje', '').strip()
    if (info_clean.startswith('"') and info_clean.endswith('"')) or (info_clean.startswith("'") and info_clean.endswith("'")):
        info_clean = info_clean[1:-1].strip()
    dodatkowe_txt = f" **{info_clean}**" if info_clean else ""

    czynnosci_clean = dane.get('dodatkowe_czynnosci', '').strip()
    if (czynnosci_clean.startswith('"') and czynnosci_clean.endswith('"')) or (czynnosci_clean.startswith("'") and czynnosci_clean.endswith("'")):
        czynnosci_clean = czynnosci_clean[1:-1].strip()
    # jedno pole „Dodatkowe informacje” – ewentualne stare „czynności” dołączamy do niego
    if czynnosci_clean:
        info_clean = f"{info_clean} {czynnosci_clean}".strip() if info_clean else czynnosci_clean
        dodatkowe_txt = f" **{info_clean}**"
    dodatkowe_czynnosci_txt = ""

    area_txt = f" o powierzchni {dane['area_m2']} m²" if dane.get('area_m2') else ""
    masa_class_txt = ""
    if dane.get('masa_class') and dane['substrate'] == "masa samorozlewna":
        masa_class_txt = f" (ocena podłoża: {ocena_tekst})"
        if dane['masa_class'] == "C20" and dane['flooring_type'] in ["lvt cienkie", "pcv w rolce", "wykładzina dywanowa"]:
            masa_class_txt += " (klasa wytrzymałości masy jest właściwa do zastosowania w użytku mieszkaniowym)"
    
    dry_joint_warning_txt = ""
    if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)" and dane['flooring_type'] in ["lvt cienkie", "pcv w rolce", "wykładzina dywanowa"]:
        dry_joint_warning_txt = " **Uwaga: Przy montażu cienkich okładzin na suchym jastrychu istnieje ryzyko wystąpienia efektu odznaczania się łączeń pomiędzy elementami. Zaleca się wylanie masy lub co najmniej zaszpachlowanie łączeń.**"

    full_opt_report = f"Podłoże pod planowaną okładzinę ({dane['flooring_type']}) stanowi {dane['substrate']}{masa_class_txt}{area_txt}{age_txt}.{demolition_txt}{heat_txt}{curing_txt}{dil_txt}{klaw_txt}{pek_txt}{holes_txt}{local_level_txt}{level_txt}{whole_fleece_txt}{whole_rp_txt}{local_fleece_txt}{residues_txt}{already_levelled_txt} {vent_txt}{evenness_txt}{dry_joint_warning_txt}"
    full_opt_report = full_opt_report.rstrip() + (f" {dodatkowe_txt.strip()}" if dodatkowe_txt else "")
    rep.write(f"**a) oględziny optyczne:** {full_opt_report}")
    
    presso_valid = [str(p) for p in dane.get('presso_results', []) if p is not None]
    
    tests_out = []
    if dane.get('test_hammer'): tests_out.append(f"- Młotek: {dane['test_hammer']}")
    if dane.get('test_ripper'): tests_out.append(f"- Rysik: {dane['test_ripper']}")
    if dane.get('test_brush'): tests_out.append(f"- Szczotka: {dane['test_brush']}")
    if presso_valid: tests_out.append(f"- Wyniki PressoMess: {', '.join(presso_valid)} N/mm²")
    ocena_ogolna_val = dane['strength_labels'][dane['strength_val']].split('(')[0].strip()
    tests_out.append(f"- Ocena ogólna: **{ocena_ogolna_val}**")
    
    tests_str = "\n".join(tests_out)
    rep.write(f"**b) badanie wytrzymałości:**\n{tests_str}")
    
    if dane.get('moisture') is not None:
        if isinstance(dane['moisture'], str):
            moisture_status = "POZYTYWNY" if dane['moisture'] in ["sucha", "suche"] else "NEGATYWNY"
            jastrych_moisture = dane.get('jastrych_moisture')
            podklad_moisture = dane.get('podklad_moisture')
            if jastrych_moisture is not None:
                jastrych_status = "POZYTYWNY" if jastrych_moisture <= dane['limit'] else "NEGATYWNY"
                if jastrych_status == "NEGATYWNY":
                    moisture_status = "NEGATYWNY"
                if dane.get('substrate') == "płyta fundamentowa":
                    em_status = dane.get('emissions_test')
                    em_status_txt = em_status.upper() if em_status else "NIE BADANO"
                    if em_status == "negatywny":
                        moisture_status = "NEGATYWNY"
                        jastrych_status = "NEGATYWNY"
                    rep.write(f"**c) badanie wilgotności:** Ocena wilgotności masy samorozlewnej: **{dane['moisture'].upper()}** — **Wynik: {moisture_status}**")
                    rep.write(f"  - Wilgotność płyty fundamentowej pod masą: **{jastrych_moisture} %** (Norma: {dane['limit']} %) — **Wynik: {jastrych_status}**")
                    rep.write(f"  - Badanie emisyjności metodą KRL pod masą: **{em_status_txt}**")
                else:
                    rep.write(f"**c) badanie wilgotności:** Ocena wilgotności masy samorozlewnej: **{dane['moisture'].upper()}** — **Wynik: {moisture_status}**")
                    rep.write(f"  - Wilgotność jastrychu pod masą: **{jastrych_moisture} % CM** (Norma: {dane['limit']} % CM) — **Wynik: {jastrych_status}**")
            elif podklad_moisture is not None:
                podklad_status = "POZYTYWNY" if podklad_moisture == "suchy" else "NEGATYWNY"
                if podklad_status == "NEGATYWNY":
                    moisture_status = "NEGATYWNY"
                rep.write(f"**c) badanie wilgotności:** Ocena wilgotności masy samorozlewnej: **{dane['moisture'].upper()}** — **Wynik: {moisture_status}**")
                rep.write(f"  - Ocena wilgotności podkładu pod masą: **{podklad_moisture.upper()}** — **Wynik: {podklad_status}**")
            else:
                rep.write(f"**c) badanie wilgotności:** Ocena wilgotności masy samorozlewnej: **{dane['moisture'].upper()}** — **Wynik: {moisture_status}**")
        else:
            moisture_status = "POZYTYWNY" if dane['moisture'] <= dane['limit'] else "NEGATYWNY"
            if dane.get('substrate') == "płyta fundamentowa":
                em_status = dane.get('emissions_test')
                em_status_txt = em_status.upper() if em_status else "NIE BADANO"
                if em_status == "negatywny":
                    moisture_status = "NEGATYWNY"
                rep.write(f"**c) badanie wilgotności:** Wynik badania wilgotności podłoża: **{dane['moisture']} %** (Norma: {dane['limit']} %) — **Wynik: {moisture_status}**")
                rep.write(f"  - Badanie emisyjności metodą KRL: **{em_status_txt}**")
            else:
                rep.write(f"**c) badanie wilgotności:** Wynik badania wilgotności metodą CM: **{dane['moisture']} % CM** (Norma: {dane['limit']} % CM) — **Wynik: {moisture_status}**")
    else:
        if dane['substrate'] in ["podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB"]:
            rep.write("**c) badanie wilgotności:** Nie dotyczy — podłoże drewniane.")
        elif dane['substrate'] == "płytki ceramiczne":
            rep.write("**c) badanie wilgotności:** Nie dotyczy — podłoże ceramiczne.")
        elif dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)":
            rep.write("**c) badanie wilgotności:** Nie dotyczy — suchy jastrych.")
        else:
            rep.write("**c) badanie wilgotności:** Nie dotyczy.")

    klimat = []
    if dane.get('temp_air') is not None: klimat.append(f"Temperatura powietrza: {dane['temp_air']} °C")
    if dane.get('hum_air') is not None: klimat.append(f"Wilgotność powietrza: {dane['hum_air']} %")
    if klimat:
        rep.write(f"**d) warunki klimatyczne:** {', '.join(klimat)}.")

PRODUCTS_WAKOL = {
    'PU 280 (1W)': {'name': 'WAKOL PU 280 (1 warstwa)', 'usage': 150, 'sizes': [11, 5], 'text': FULL_PU280_1W, 'price': 54.27},
    'PU 280 (Bariera)': {'name': 'WAKOL PU 280 (bariera)', 'usage': 250, 'sizes': [11, 5], 'text': FULL_PU280_BARRIER, 'price': 54.27},
    'PU 280 (Bariera Płyta)': {'name': 'WAKOL PU 280 (bariera)', 'usage': 250, 'sizes': [11, 5], 'text': FULL_PU280_BARRIER_PLYTA, 'price': 54.27},
    'PU 235 (1W)': {'name': 'WAKOL PU 235 (1 warstwa)', 'usage': 150, 'sizes': [11], 'text': FULL_PU235_1W, 'price': 50.60},
    'PU 235 (Bariera)': {'name': 'WAKOL PU 235 (bariera)', 'usage': 250, 'sizes': [11], 'text': FULL_PU235_BARRIER, 'price': 50.60},
    'PS 275': {'name': 'WAKOL PS 275', 'usage': 700, 'sizes': [11], 'text': FULL_PS275, 'price': 19.08},
    'D 3004': {'name': 'WAKOL D 3004', 'usage': 75, 'sizes': [10, 5], 'text': FULL_D3004, 'price': 23.32},
    'D 3045': {'name': 'WAKOL D 3045 (mostek sczepny)', 'usage': 150, 'sizes': [12, 6], 'text': FULL_D3045, 'price': 25.00},
    'D 3055': {'name': 'WAKOL D 3055', 'usage': 150, 'sizes': [10, 5], 'text': FULL_D3055, 'price': 16.96},
    'PU 225': {'name': 'WAKOL PU 225 (klej)', 'usage': 1250, 'sizes': [10], 'text': "", 'price': 13.55},
    'MS 230': {'name': 'WAKOL MS 230 (klej)', 'usage': 1350, 'sizes': [18], 'text': "", 'price': 15.00},
    'MS 230 (B11 cement)': {'name': 'WAKOL MS 230 (klej)', 'usage': 1150, 'sizes': [18], 'text': "", 'price': 15.00},
    'MS 230 (B5 masa)': {'name': 'WAKOL MS 230 (klej)', 'usage': 900, 'sizes': [18], 'text': "", 'price': 15.00},
    'MS 260 (B11 cement)': {'name': 'WAKOL MS 260 (klej)', 'usage': 1150, 'sizes': [18], 'text': "", 'price': 13.46},
    'MS 260 (B5 masa)': {'name': 'WAKOL MS 260 (klej)', 'usage': 900, 'sizes': [18], 'text': "", 'price': 13.46},
    'MS 260': {'name': 'WAKOL MS 260 (klej)', 'usage': 1350, 'sizes': [18], 'text': "", 'price': 13.46},
    'MS 552': {'name': 'WAKOL MS 552 (klej do stref mokrych)', 'usage': 350, 'sizes': [13], 'text': "", 'price': 62.87},
    'D 3318': {'name': 'WAKOL D 3318 (klej)', 'usage': 350, 'sizes': [13], 'text': "", 'price': 17.60},
    'Z 645': {'name': 'WAKOL Z 645 (masa naprawcza)', 'usage': 1.6, 'sizes': [25], 'text': "", 'price': 4.26},
    'Z 645 (bruzdowane)': {'name': 'WAKOL Z 645 (masa szpachlowa)', 'usage': 2000, 'sizes': [25], 'text': "", 'price': 4.26},
    'Z 625': {'name': 'WAKOL Z 625 (masa samorozlewna)', 'usage_per_mm': 1.6, 'sizes': [25], 'text': FULL_Z625, 'price': 4.09},
    'Z 635': {'name': 'WAKOL Z 635 (masa samorozlewna)', 'usage_per_mm': 1.6, 'sizes': [25], 'text': FULL_Z635, 'price': 3.18},
    'Z 675': {'name': 'WAKOL Z 675 (masa samorozlewna)', 'usage_per_mm': 1.6, 'sizes': [25], 'text': FULL_Z675, 'price': 2.81},
    'D 3004 (bruzdowane)': {'name': 'WAKOL D 3004 (koncentrat)', 'usage': 75, 'sizes': [10, 5], 'text': "", 'price': 23.32},
    'AR 150': {'name': 'WAKOL AR 150 (siatka zbrojeniowa)', 'usage': 1000, 'sizes': [50], 'text': "", 'price': 8.06},
    'EM 140': {'name': 'WAKOL EM 140 (mata flizelinowa)', 'usage': 1000, 'sizes': [50], 'unit': 'm²', 'text': FULL_EM140, 'price': 17.67},
    'TS 102': {'name': 'WAKOL TS 102 (mata gumowo-korkowa 2 mm)', 'usage': 1000, 'sizes': [30], 'unit': 'm²', 'text': FULL_TS102, 'price': 22.28},
    'D 3060': {'name': 'WAKOL D 3060 (plastyfikator)', 'usage': 1000, 'sizes': [10], 'text': "", 'price': 26.00},
    'D 3080': {'name': 'WAKOL D 3080 (izolacja przeciwwilgociowa)', 'usage': 180, 'sizes': [11], 'text': FULL_D3080, 'price': 85.00},
    'PU 280 (RP)': {'name': 'WAKOL PU 280 (grunt dla RP)', 'usage': 200, 'sizes': [11, 5], 'text': "* Zalecamy zagruntowanie całej powierzchni podłoża gruntówką wzmacniającą **WAKOL PU 280**. Aplikować wałkiem. Nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie ok. 200 g/m². Czas schnięcia 1 godzina. Czas do montażu – 24 godziny.", 'price': 54.27},
    'Płyta poliestrowa': {'name': 'WAKOL RP 704 (płyta poliestrowa)', 'usage': 1000, 'sizes': [0.6], 'unit': 'm²', 'text': "* Na tak przygotowane podłoże zalecamy przyklejenie płyty poliestrowej o grubości 4 mm **WAKOL RP 704**. Należy przyklejać klejem 2K PU (**WAKOL PU 225**). Płytę poliestrową po ułożeniu należy docisnąć. Płytę można docinać, używając noża trapezowego. Można układać parkiet, jeśli tylko klejona płyta nie przesuwa się w trakcie chodzenia po niej.", 'price': 22.05},
    'RP 104': {'name': 'WAKOL RP 104 (płyta odsprzęgająca)', 'usage': 1000, 'sizes': [0.6], 'unit': 'm²', 'text': "* Na tak przygotowane podłoże zalecamy przyklejenie płyty odsprzęgającej o grubości 4 mm **WAKOL RP 104**. Należy przyklejać klejem 2K PU (**WAKOL PU 225**). Płytę po ułożeniu należy docisnąć. Płytę można docinać, używając noża trapezowego. Można układać deski, jeśli tylko klejona płyta nie przesuwa się w trakcie chodzenia po niej.", 'price': 22.05},
    'PS 205': {'name': 'WAKOL PS 205 (żywica lana)', 'sizes': [1], 'unit': 'kpl.', 'text': "", 'price': 48.40},
    'D 3307': {'name': 'WAKOL D 3307 (klej do PCV)', 'usage': 315, 'sizes': [13], 'text': "", 'price': 18.29},
    'D 3308': {'name': 'WAKOL D 3308 (klej do wykładziny)', 'usage': 425, 'sizes': [13], 'text': "", 'price': 38.91},
    'Piasek kwarcowy': {'name': 'Piasek kwarcowy (worek 25 kg)', 'usage': 1.0, 'sizes': [25], 'text': "", 'price': 4.41},
    'KR 417': {'name': 'Uzin KR 417 (żywica do zalewania rur)', 'usage': 2000, 'sizes': [8], 'text': '', 'price': 71.00},
    'RR 201': {'name': 'Uzin RR 201 (mata zbrojąca)', 'usage': 1000, 'sizes': [60], 'unit': 'm²', 'text': '', 'price': 36.59},
}

_M_ECO_PU1K_1W = "* Zalecamy wykonanie gruntowania wzmacniającego poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **ECO PRIM PU 1K TURBO**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie **ok. 200 g/m²**. **Czas schnięcia – 2 godziny**."
_M_ECO_PU1K_BARRIER = "* Z uwagi na podwyższoną wilgotność zalecamy stworzenie **bariery przeciwwilgociowej** poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **ECO PRIM PU 1K TURBO**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **200 g/m²**. **Czas schnięcia – 2 godziny**. 2. warstwa **150 g/m²** – **czas schnięcia – 2 godziny**. **Czas do klejenia: 72 godziny od zagruntowania**."
_M_ECO_PU1K_BARRIER_PLYTA = "* Z uwagi na funkcję i grubość płyty fundamentowej zalecamy stworzenie **bariery przeciwwilgociowej** poprzez zagruntowanie powierzchni podłoża gruntówką poliuretanową **ECO PRIM PU 1K TURBO**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **200 g/m²**. **Czas schnięcia – 2 godziny**. 2. warstwa **150 g/m²** – **czas schnięcia – 2 godziny**. **Czas do klejenia: 72 godziny od zagruntowania**."
_M_ECO_PU1K_RP = "* Zalecamy zagruntowanie całej powierzchni podłoża gruntówką poliuretanową **ECO PRIM PU 1K TURBO**. Aplikować wałkiem. Nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie ok. 200 g/m². Czas schnięcia 2 godziny. Czas do montażu – 24 godziny."
_M_PROSFAS = "* Zalecamy aplikację gruntówki wzmacniającej **PROSFAS** wałkiem lub pędzlem. Zużycie **ok. 1,5 kg/m²**. Aplikując **PROSFAS**, należy zwrócić uwagę, aby dobrze wchłaniał się w podłoże i unikać powstawania kałuż na powierzchni jastrychu. **Po 7 dniach schnięcia** powierzchnię należy **przeszlifować papierem o gradacji 24–40** i dokładnie odkurzyć."
_M_ECO_PU1K_1W_S = "* Zalecamy wykonanie gruntowania wzmacniającego poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **ECO PRIM PU 1K**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie **ok. 200 g/m²**. **Czas schnięcia – 24 godziny**."
_M_ECO_PU1K_BARRIER_S = "* Zalecamy wykonanie **bariery przeciwwilgociowej** poprzez dwukrotne zagruntowanie gruntówką poliuretanową **ECO PRIM PU 1K**. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **200 g/m²**. **Czas schnięcia – 24 godziny**. 2. warstwa: zużycie **150 g/m²**. **Czas schnięcia – 24 godziny**. **Czas klejenia 72 godziny od zagruntowania**."
_M_ECO_GRIP = "* Zalecamy zaaplikowanie mostka sczepnego **ECO PRIM GRIP PLUS**. Aplikować równomiernie wałkiem. Zużycie wynosi **ok. 200 g/m²**. **Czas schnięcia 1 godzina**."
_M_PRIMER_G_PRO = "* Zagruntować podłoże koncentratem gruntówki dyspersyjnej **MAPEI Primer G Pro**. Proporcje mieszania: 1 część koncentratu + 1 część wody. **Czas schnięcia 1 godzina**. Zużycie rozcieńczonej mikstury ok. 200 g/m², co daje zużycie koncentratu na poziomie **ok. 100 g/m²**."
_M_ECO_PRIM_T_PLUS = "* Zalecamy zagruntowanie całej powierzchni jastrychu gruntówką dyspersyjną **MAPEI Eco Prim T Plus** - aplikacja wałkiem **ok. 150 g/m²**. **Czas schnięcia ok. 1 godziny**."
_M_PLANOLIT_115 = "* Wylać masę wyrównawczą **MAPEI Planolit 115** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji 5,75 – 6,00 litrów wody na 23 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,6 kg/m²/mm. Możliwość chodzenia po 3 – 4 godzinach. Możliwość klejenia okładzin przy warstwie do 3 mm – po 24 godzinach, przy większych grubościach czas ten ulega wydłużeniu."
_M_ULTRAPLAN_RENOVATION = "* Wylać masę wyrównawczą **MAPEI Ultraplan Renovation** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji ok. 4,5 litrów wody na 23 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,6 kg/m²/mm. Możliwość chodzenia po 4 – 5 godzinach. Możliwość klejenia podłóg przy warstwie do 3 mm – po 24 godzinach, przy warstwie do 10 mm – po 48 godzinach, przy warstwie do 30 mm – po 72 godzinach."
_M_MAPETEX_VLIES = "* Na zagruntowaną i wyschniętą powierzchnię przykleić matę flizelinową **Mapetex Vlies** przy użyciu kleju poliuretanowego (szpachla B11, zużycie: 1250 g/m²). Matę dociskać równomiernie wałkiem do podłoża. Montaż okładziny można rozpocząć w momencie, gdy mata jest stabilnie związana z podkładem."
_M_ULTRAPLAN_MAXI = "* Wylać masę wyrównawczą **MAPEI Ultraplan Maxi** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji 4,75 – 5,00 litrów wody na 25 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,7 kg/m²/mm. Możliwość chodzenia po 3 godzinach. Możliwość klejenia podłóg drewnianych przy warstwie do 5 mm – po 24 godzinach, przy warstwie do 10 mm – po 48 godzinach, przy warstwie do 30 mm – po 72 godzinach."

PRODUCTS_MAPEI = {
    k: dict(v, name=v['name'].replace('WAKOL', 'Mapei'), text='', price=0.0)
    for k, v in PRODUCTS_WAKOL.items()
}

PRODUCTS_MAPEI.update({
    'PU 280 (1W)':           {'name': 'Mapei ECO PRIM PU 1K TURBO (1 warstwa)', 'usage': 200,  'sizes': [10],          'text': _M_ECO_PU1K_1W,           'price': 53.66},
    'PU 280 (Bariera)':      {'name': 'Mapei ECO PRIM PU 1K TURBO (bariera)',   'usage': 350,  'sizes': [10],          'text': _M_ECO_PU1K_BARRIER,       'price': 53.66},
    'PU 280 (Bariera Płyta)':{'name': 'Mapei ECO PRIM PU 1K TURBO (bariera)',   'usage': 350,  'sizes': [10],          'text': _M_ECO_PU1K_BARRIER_PLYTA, 'price': 53.66},
    'PU 280 (RP)':           {'name': 'Mapei ECO PRIM PU 1K TURBO (grunt dla RP)','usage': 200,'sizes': [10],          'text': _M_ECO_PU1K_RP,            'price': 53.66},
    'PU 235 (1W)':           {'name': 'Mapei ECO PRIM PU 1K (1 warstwa)',       'usage': 200,  'sizes': [10, 5],       'text': _M_ECO_PU1K_1W_S,          'price': 51.95},
    'PU 235 (Bariera)':      {'name': 'Mapei ECO PRIM PU 1K (bariera)',         'usage': 350,  'sizes': [10, 5],       'text': _M_ECO_PU1K_BARRIER_S,     'price': 51.95},
    'PS 275':                {'name': 'Mapei PROSFAS',                           'usage': 1500, 'sizes': [25],          'text': _M_PROSFAS,                 'price': 8.46},
    'D 3045':                {'name': 'Mapei ECO PRIM GRIP PLUS',               'usage': 200,  'sizes': [10, 5, 1],    'text': _M_ECO_GRIP,                'price': 14.63},
    'D 3004':                {'name': 'Mapei Primer G Pro',                      'usage': 100,  'sizes': [20, 10, 5, 1],'unit': 'L', 'text': _M_PRIMER_G_PRO, 'price': 10.98},
    'D 3004 (bruzdowane)':   {'name': 'Mapei Primer G Pro (koncentrat)',         'usage': 100,  'sizes': [20, 10, 5, 1],'unit': 'L', 'text': "",             'price': 10.98},
    'D 3055':                {'name': 'Mapei Eco Prim T Plus',                   'usage': 150,  'sizes': [20, 5],       'text': _M_ECO_PRIM_T_PLUS,         'price': 29.68},
    'Z 675':                 {'name': 'Mapei Planolit 115 (masa samorozlewna)',  'usage_per_mm': 1.6, 'sizes': [23],    'text': _M_PLANOLIT_115,            'price': 2.12},
    'Z 635':                 {'name': 'Mapei Ultraplan Renovation (masa samorozlewna)', 'usage_per_mm': 1.6, 'sizes': [23], 'text': _M_ULTRAPLAN_RENOVATION, 'price': 2.30},
    'Z 625':                 {'name': 'Mapei Ultraplan Maxi (masa samorozlewna)', 'usage_per_mm': 1.7, 'sizes': [25],  'text': _M_ULTRAPLAN_MAXI,          'price': 2.93},
    'Z 645':                 {'name': 'Mapei Nivo Rapid (masa naprawcza)',       'usage': 1.6,  'sizes': [25],          'text': "",                         'price': 5.14},
    'Z 645 (bruzdowane)':    {'name': 'Mapei Nivo Rapid (masa szpachlowa)',      'usage': 2000, 'sizes': [25],          'text': "",                         'price': 5.14},
    'D 3060':                {'name': 'Mapei Latex Plus (plastyfikator)',         'usage': 1000, 'sizes': [10, 6, 1.5], 'unit': 'kg', 'text': "",                   'price': 28.46},
    'PU 225':                {'name': 'Mapei Ultrabond ECO P909 2K (klej)',      'usage': 1250, 'sizes': [10, 5],          'text': "",                         'price': 17.89},
    'MS 260':                {'name': 'Mapei Ultrabond Eco S955 1K (klej)',      'usage': 1350, 'sizes': [14],          'text': "",                         'price': 21.48},
    'MS 230':                {'name': 'Mapei Ultrabond ECO S948 1K (klej)',      'usage': 1350, 'sizes': [15],          'text': "",                         'price': 29.27},
    'MS 230 (B11 cement)':   {'name': 'Mapei Ultrabond ECO S948 1K (klej)',      'usage': 1150, 'sizes': [15],          'text': "",                         'price': 29.27},
    'MS 230 (B5 masa)':      {'name': 'Mapei Ultrabond ECO S948 1K (klej)',      'usage': 900,  'sizes': [15],          'text': "",                         'price': 29.27},
    'MS 260 (B11 cement)':                {'name': 'Mapei Ultrabond Eco S955 1K (klej)',      'usage': 1150, 'sizes': [14],          'text': "",                         'price': 21.48},
    'MS 260 (B5 masa)':                {'name': 'Mapei Ultrabond Eco S955 1K (klej)',      'usage': 900, 'sizes': [14],          'text': "",                         'price': 21.48},
    'MS 552':                {'name': 'Mapei Ultrabond ECO MS 4LVT (klej)',      'usage': 350,  'sizes': [7],           'text': "",                         'price': 42.39},
    'D 3318':                {'name': 'Mapei Ultrabond ECO 4 LVT (klej)',        'usage': 300,  'sizes': [14, 4],       'text': "",                         'price': 18.58},
    'D 3308':                {'name': 'Mapei Rollcoll (klej do wykładziny)',     'usage': 400,  'sizes': [16, 5, 1],    'text': "",                         'price': 22.44},
    'PS 205':                {'name': 'Mapei Epo Grip (żywica lana)',            'sizes': [10, 2], 'unit': 'kg', 'text': "",                               'price': 77.24},
    'AR 150':                {'name': 'Mapei MAPETHERM NET 150 (siatka zbrojeniowa)', 'usage': 1000, 'sizes': [50],    'text': "",                         'price': 3.55},
    'EM 140':                {'name': 'WAKOL EM 140 (mata flizelinowa)', 'usage': 1000, 'sizes': [50], 'unit': 'm²', 'text': FULL_EM140, 'price': 17.67},
    'RP 104':                {'name': 'Mapei RP 104 (płyta odsprzęgająca)',          'usage': 1000, 'sizes': [0.6], 'unit': 'm²', 'text': "* Na tak przygotowane podłoże zalecamy przyklejenie płyty odsprzęgającej **Mapei RP 104**. Należy przyklejać klejem 2K PU (**Mapei Ultrabond ECO P909 2K (klej)**). Płytę po ułożeniu należy docisnąć. Płytę można docinać, używając noża trapezowego. Można układać deski, jeśli tylko klejona płyta nie przesuwa się w trakcie chodzenia po niej.", 'price': 22.05},
})
_U_MULTIMOL = "* Na zagruntowaną i wyschniętą powierzchnię przykleić matę flizelinową **Uzin Multimol** przy użyciu kleju poliuretanowego (szpachla B11, zużycie: 1250 g/m²). Matę dociskać równomiernie wałkiem do podłoża. Montaż okładziny można rozpocząć w momencie, gdy mata jest stabilnie związana z podkładem."
_U_PE280 = "* Zaaplikować mostek sczepny **Uzin PE 280** równomiernie za pomocą wałka. Zużycie wynosi **ok. 150 g/m²**. **Czas schnięcia 45 minut.**"
_U_PE350 = "* Zagruntować podłoże gruntówką dyspersyjną **Uzin PE 350** - aplikacja wałkiem **ok. 150 g/m²**. **Czas schnięcia: 30–60 minut.**"
_U_NC170 = "* Wylać masę wyrównawczą **Uzin NC 170 LevelStar** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji ok. 6,5 litrów wody na 25 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,5 kg/m²/mm. Możliwość chodzenia po 1,5 – 2 godzinach. Możliwość klejenia podłóg drewnianych przy warstwie do 5 mm – po 15 godzinach, przy warstwie do 10 mm – po 24 godzinach, przy warstwie do 20 mm – po 72 godzinach."
_U_NC150 = "* Wylać masę wyrównawczą **Uzin NC 150** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji 6,00 – 6,50 litrów wody na 25 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,5 kg/m²/mm. Możliwość chodzenia po 2 – 3 godzinach. Możliwość klejenia podłóg przy warstwie do 3 mm – po 24 godzinach, przy warstwie do 5 mm – po 48 godzinach, przy warstwie do 10 mm – po 72 godzinach."
_U_NC146 = "* Wylać masę wyrównawczą **Uzin NC 146** - wymieszać ją w czystym naczyniu z zimną wodą w proporcji 5,75 – 6,25 litrów wody na 25 kg masy. Mieszać, unikając tworzenia się grudek. Prędkość obrotowa mieszadła może wynosić max. 600 obrotów na minutę. Wymieszaną masę nanosić w żądanej grubości na podłoże przy pomocy szpachli, łaty lub rakli. Przed pracą należy zwrócić uwagę na obecność wypełnień fug przy ścianach.\nZużycie ok. 1,5 kg/m²/mm. Możliwość chodzenia po 3 – 5 godzinach. Możliwość klejenia okładzin przy warstwie do 3 mm – po 24 godzinach, przy warstwie do 5 mm – po 48 godzinach, przy warstwie do 8 mm – po 72 godzinach."
_U_PE460 ="* Zalecamy aplikację gruntówki wzmacniającej **Uzin PE 460** w dwóch warstwach – grubym wałkiem sznurkowym, zużycie w sumie **ok. 600 g/m²**. Każda z warstw po **300 g/m²**, aplikowane po sobie w odstępie jednej godziny. Aplikując gruntówkę **Uzin PE 460**, należy zwrócić uwagę, aby dobrze wchłaniała się w podłoże i unikać powstawania kałuż na powierzchni jastrychu. Po nałożeniu drugiej warstwy gruntówki w razie potrzeby wykonać posypkę z piasku kwarcowego. **Po 5 dniach schnięcia** powierzchnię należy **przeszlifować papierem o gradacji 24–40**, usuwając przyklejony do powierzchni piasek kwarcowy i dokładnie odkurzyć."
_U_PE390 ="* Zalecamy zagruntowanie całej powierzchni jastrychu gruntówką dyspersyjną **Uzin PE 390** - aplikacja wałkiem **ok. 150 g/m²**. **Czas schnięcia ok. 60 minut**."
_U_PE412_1W ="* Zalecamy wykonanie gruntowania wzmacniającego poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **Uzin PE 412**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie **ok. 150 g/m²**. **Czas schnięcia – 12 godzin**."
_U_PE412_BARRIER = "* Zalecamy wykonanie **bariery przeciwwilgociowej** poprzez dwukrotne zagruntowanie gruntówką poliuretanową **Uzin PE 412**. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **ok. 150 g/m²**. **Czas schnięcia – 12 godzin**. 2. warstwa: zużycie **ok. 100 g/m²**. **Czas schnięcia – 12 godzin**. **Czas klejenia 72 godziny od zagruntowania**."
_U_PE414_1W ="* Zalecamy wykonanie gruntowania wzmacniającego poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **Uzin PE 414 BiTurbo**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie **ok. 150 g/m²**. **Czas schnięcia – jedna godzina**."
_U_PE414_BARRIER = "* Z uwagi na podwyższoną wilgotność zalecamy stworzenie **bariery przeciwwilgociowej** poprzez zagruntowanie powierzchni jastrychu gruntówką poliuretanową **Uzin PE 414 BiTurbo**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **150 g/m²**. **Czas schnięcia – jedna godzina**. 2. warstwa **100 g/m²** - **czas schnięcia – jedna godzina**. **Czas do klejenia: 72 godziny od zagruntowania**."
_U_PE414_BARRIER_PLYTA = "* Z uwagi na funkcję i grubość płyty fundamentowej zalecamy stworzenie **bariery przeciwwilgociowej** poprzez zagruntowanie powierzchni podłoża gruntówką poliuretanową **Uzin PE 414 BiTurbo**. Aplikować wałkiem. Podczas aplikacji nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. 1. warstwa nałożona wałkiem **150 g/m²**. **Czas schnięcia – jedna godzina**. 2. warstwa **100 g/m²** - **czas schnięcia – jedna godzina**. **Czas do klejenia: 72 godziny od zagruntowania**."
_U_PE414_RP = "* Zalecamy zagruntowanie całej powierzchni podłoża gruntówką poliuretanową **Uzin PE 414 BiTurbo**. Aplikować wałkiem. Nie zostawiać kałuż, tj. zbierać nadmiar niewchłoniętej gruntówki. Zużycie ok. 200 g/m². Czas schnięcia 1 godzina. Czas do montażu – 24 godziny."
_U_PLYTA_RP = "* Na tak przygotowane podłoże zalecamy przyklejenie płyty poliestrowej o grubości 4 mm **Uzin Multimol Top 4**. Należy przyklejać klejem 2K PU (**Uzin MK 90**). Płytę poliestrową po ułożeniu należy docisnąć. Płytę można docinać, używając noża trapezowego. Można układać parkiet, jeśli tylko klejona płyta nie przesuwa się w trakcie chodzenia po niej."

PRODUCTS_UZIN = {
    k: dict(v, name=v['name'].replace('WAKOL', 'Uzin'), text='', price=0.0)
    for k, v in PRODUCTS_WAKOL.items()
}

PRODUCTS_UZIN.update({
    'PU 280 (1W)':           {'name': 'Uzin PE 414 BiTurbo (1 warstwa)', 'usage': 150, 'sizes': [12, 6, 0.9], 'text': _U_PE414_1W,           'price': 76.56},
    'PU 280 (Bariera)':      {'name': 'Uzin PE 414 BiTurbo (bariera)',   'usage': 250, 'sizes': [12, 6, 0.9], 'text': _U_PE414_BARRIER,       'price': 76.56},
    'PU 280 (Bariera Płyta)':{'name': 'Uzin PE 414 BiTurbo (bariera)',   'usage': 250, 'sizes': [12, 6, 0.9], 'text': _U_PE414_BARRIER_PLYTA, 'price': 76.56},
    'PU 280 (RP)':           {'name': 'Uzin PE 414 BiTurbo (grunt dla RP)', 'usage': 200, 'sizes': [12, 6, 0.9], 'text': _U_PE414_RP,        'price': 76.56},
    'PU 235 (1W)':           {'name': 'Uzin PE 412 (1 warstwa)',            'usage': 150, 'sizes': [12],    'text': _U_PE412_1W,         'price': 84.06},
    'PU 235 (Bariera)':      {'name': 'Uzin PE 412 (bariera)',              'usage': 250, 'sizes': [12],    'text': _U_PE412_BARRIER,    'price': 84.06},
    'PS 275':                {'name': 'Uzin PE 460',                        'usage': 600,  'sizes': [10, 5, 0.75],    'text': _U_PE460,           'price': 142.28},
    'Z 645':                 {'name': 'Uzin NC 182 (masa naprawcza)',        'usage': 1.6,  'sizes': [20],    'text': "",                 'price': 5.28},
    'Z 645 (bruzdowane)':    {'name': 'Uzin NC 182 (masa szpachlowa)',       'usage': 2000, 'sizes': [20],    'text': "",                 'price': 5.28},
    'D 3055':                {'name': 'Uzin PE 390',                        'usage': 150,  'sizes': [10],    'text': _U_PE390,         'price': 24.39},
    'MS 230':                {'name': 'Uzin MK 140 (klej)',                 'usage': 1350, 'sizes': [16, 12],    'text': "",                'price': 21.85},
    'MS 230 (B11 cement)':   {'name': 'Uzin MK 140 (klej)',                 'usage': 1150, 'sizes': [16, 12],    'text': "",                'price': 21.85},
    'MS 230 (B5 masa)':      {'name': 'Uzin MK 140 (klej)',                 'usage': 900,  'sizes': [16, 12],    'text': "",                'price': 21.85},
    'MS 260 (B11 cement)':                {'name': 'Uzin MK 200 (klej)',                 'usage': 1150, 'sizes': [16],    'text': "",                'price': 25.91},
    'MS 260 (B5 masa)':                {'name': 'Uzin MK 200 (klej)',                 'usage': 900, 'sizes': [16],    'text': "",                'price': 25.91},
    'MS 260':                {'name': 'Uzin MK 200 (klej)',                 'usage': 1350, 'sizes': [16],    'text': "",                'price': 25.91},
    'PU 225':                {'name': 'Uzin MK 90 (klej)',                  'usage': 1250, 'sizes': [10],    'text': "",                'price': 19.51},
    'MS 552':                {'name': 'Uzin KE 68 (klej do stref mokrych)', 'usage': 350,  'sizes': [8.5],   'text': "",                'price': 76.52},
    'D 3318':                {'name': 'Uzin KE 66 (klej)',                  'usage': 350,  'sizes': [14, 6], 'text': "",                'price': 23.81},
    'D 3307':                {'name': 'Uzin KE 418 (klej do PCV)',          'usage': 315,  'sizes': [14, 6], 'text': "",                'price': 21.78},
    'D 3308':                {'name': 'Uzin KE 418 (klej do wykładziny)',   'usage': 315,  'sizes': [14, 6], 'text': "",                'price': 21.78},
    'Z 675':                 {'name': 'Uzin NC 146 (masa samorozlewna)',     'usage_per_mm': 1.6, 'sizes': [25], 'text': _U_NC146,          'price': 4.23},
    'Z 635':                 {'name': 'Uzin NC 150 (masa samorozlewna)',     'usage_per_mm': 1.5, 'sizes': [25], 'text': _U_NC150,          'price': 3.90},
    'Z 625':                 {'name': 'Uzin NC 170 LevelStar (masa samorozlewna)', 'usage_per_mm': 1.5, 'sizes': [25], 'text': _U_NC170,     'price': 7.48},
    'D 3004':                {'name': 'Uzin PE 350',                               'usage': 150,        'sizes': [10],   'text': _U_PE350,      'price': 22.76},
    'D 3004 (bruzdowane)':   {'name': 'Uzin PE 350 (koncentrat)',                  'usage': 150,        'sizes': [10],   'text': _U_PE350,      'price': 22.76},
    'D 3045':                {'name': 'Uzin PE 280 (mostek sczepny)',              'usage': 150,        'sizes': [12, 5, 1],'text': _U_PE280,   'price': 31.78},
    'PS 205':                {'name': 'Uzin KR 516 (żywica lana)',                 'sizes': [1],        'unit': 'kpl.', 'text': "", 'price': 73.17},
    'Płyta poliestrowa':              {'name': 'Uzin Multimol Top 4 (płyta poliestrowa)',  'usage': 1000,       'sizes': [0.6], 'unit': 'm²', 'text': _U_PLYTA_RP, 'price': 82.93},
    'AR 150':                {'name': 'Uzin RM (siatka zbrojeniowa)',                 'usage': 1000,       'sizes': [50], 'text': "", 'price': 12.20},
    'EM 140':                {'name': 'WAKOL EM 140 (mata flizelinowa)', 'usage': 1000, 'sizes': [50], 'unit': 'm²', 'text': FULL_EM140, 'price': 17.67},
    'RP 104':                {'name': 'Uzin Multimol Top 4 (płyta odsprzęgająca)',  'usage': 1000,       'sizes': [0.6], 'unit': 'm²', 'text': "* Na tak przygotowane podłoże zalecamy przyklejenie płyty odsprzęgającej **Uzin Multimol Top 4**. Należy przyklejać klejem 2K PU (**Uzin MK 90 (klej)**). Płytę po ułożeniu należy docisnąć. Płytę można docinać, używając noża trapezowego. Można układać deski, jeśli tylko klejona płyta nie przesuwa się w trakcie chodzenia po niej.", 'price': 82.93},
    'KR 417':                {'name': 'Uzin KR 417 (żywica do zalewania rur)',     'usage': 2000,       'sizes': [8],  'unit': 'kg', 'text': '', 'price': 71.00},
    'RR 201':                {'name': 'Uzin RR 201 (mata zbrojąca)',               'usage': 1000,       'sizes': [60], 'unit': 'm²', 'text': '', 'price': 36.59},
})

PRODUCTS = PRODUCTS_WAKOL

def _calc_combo(needed_kg, sizes, unit):
    if not sizes:
        q = math.ceil(needed_kg)
        return q, f"{q} {unit}"
    if len(sizes) == 1:
        q = math.ceil(needed_kg / sizes[0])
        return q * sizes[0], f"{q}x {sizes[0]} {unit}"
    large, small = sizes[0], sizes[1]
    best_waste = None
    best_nl, best_ns = 0, 1
    for nl in range(0, math.ceil(needed_kg / large) + 1):
        rem = needed_kg - nl * large
        ns = math.ceil(rem / small) if rem > 0 else 0
        total = nl * large + ns * small
        waste = total - needed_kg
        if waste >= -0.001:
            if best_waste is None or waste < best_waste - 0.001 or (abs(waste - best_waste) < 0.001 and nl + ns < best_nl + best_ns):
                best_waste, best_nl, best_ns = waste, nl, ns
    if best_nl == 0 and best_ns == 0:
        best_ns = 1
    bought = best_nl * large + best_ns * small
    parts = []
    if best_nl > 0: parts.append(f"{best_nl}x {large} {unit}")
    if best_ns > 0: parts.append(f"{best_ns}x {small} {unit}")
    if not parts:
        bought = small
        parts = [f"1x {small} {unit}"]
    return bought, " + ".join(parts)

def get_primer_family(name):
    name_upper = name.upper()
    for code in ["PU 280", "PU 235", "D 3004", "D 3080", "D 3045", "D 3055", "PS 275", "PS 205",
                 "ECO PRIM PU 1K", "ECO PRIM PU 1K TURBO", "PROSFAS", "PRIMER G", "ECO PRIM GRIP", "ECO PRIM T",
                 "PE 414", "PE 460", "PE 360", "PE 280", "PE 480", "PE 350"]:
        if code in name_upper:
            if code == "ECO PRIM PU 1K":
                return "ECO PRIM PU 1K"
            return code
    return None

def write_and_track(dane, rep, prod_key, custom_kg=None):
    prod = PRODUCTS[prod_key]
    if prod_key.startswith(_GRUNTY) and hasattr(rep, 'grunt_w_sekcji'):
        rep.grunt_w_sekcji = True

    is_weak_mass_fleece_case = (
        prod_key == 'PU 280 (1W)'
        and (dane.get('substrate') == "masa samorozlewna" or dane.get('already_levelled') == "TAK")
        and dane.get('strength_val') in [1, 2]
        and (dane.get('whole_fleece') == "TAK" or dane.get('local_fleece') == "TAK")
    )

    if 'written_texts' not in dane:
        dane['written_texts'] = set()

    if prod_key not in dane['written_texts']:
        if prod['text']:
            text_to_write = prod['text']
            
            family = get_primer_family(prod['name'])
            if family:
                if 'written_primers' not in dane:
                    dane['written_primers'] = set()
                is_barrier = any(x in prod_key for x in ['Bariera', 'D 3080'])
                if family in dane['written_primers'] and not is_barrier:
                    text_to_write = ""
                else:
                    dane['written_primers'].add(family)

            if text_to_write:
                if prod_key == 'EM 140' and dane.get('whole_fleece') == "TAK":
                    area = dane.get('area_m2')
                    if area:
                        text_to_write = text_to_write.replace("**WAKOL EM 140**", f"**WAKOL EM 140** w ilości **{area} m²**")
                        text_to_write = text_to_write.replace("**Mapetex Vlies**", f"**Mapetex Vlies** w ilości **{area} m²**")
                        text_to_write = text_to_write.replace("**Uzin Multimol**", f"**Uzin Multimol** w ilości **{area} m²**")
                elif prod_key == 'TS 102' and dane.get('cork_rubber_mat') == "TAK":
                    area = dane.get('area_m2')
                    if area:
                        text_to_write = text_to_write.replace("**WAKOL TS 102**", f"**WAKOL TS 102** w ilości **{area} m²**")
                elif prod_key in ['RP 104', 'Płyta poliestrowa'] and dane.get('whole_rp') == "TAK":
                    area = dane.get('area_m2')
                    if area:
                        pcs = math.ceil(area / 0.6)
                        text_to_write = text_to_write.replace("**WAKOL RP 104**", f"**WAKOL RP 104** w ilości **{pcs} szt.** (tj. **{area} m²**)")
                        text_to_write = text_to_write.replace("**Mapei RP 104**", f"**Mapei RP 104** w ilości **{pcs} szt.** (tj. **{area} m²**)")
                        text_to_write = text_to_write.replace("**Uzin Multimol Top 4**", f"**Uzin Multimol Top 4** w ilości **{pcs} szt.** (tj. **{area} m²**)")
                        text_to_write = text_to_write.replace("**WAKOL RP 704**", f"**WAKOL RP 704** w ilości **{pcs} szt.** (tj. **{area} m²**)")

                if is_weak_mass_fleece_case:
                    text_to_write = text_to_write.replace("Zużycie **ok. 150 g/m²**.", "Zużycie **ok. 200 g/m²**.")
                if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
                    text_to_write = text_to_write.replace("Wylać masę wyrównawczą", "Na przyklejoną płytę RP, **bezpośrednio, bez stosowania gruntu**, wylać masę wyrównawczą")
                    text_to_write = text_to_write.replace("Wylać cementową masę", "Na przyklejoną płytę RP, **bezpośrednio, bez stosowania gruntu**, wylać cementową masę")
                    text_to_write = text_to_write.replace("Wylać masę samopoziomującą", "Na przyklejoną płytę RP, **bezpośrednio, bez stosowania gruntu**, wylać masę samopoziomującą")
                    text_to_write = text_to_write.replace("Na rozłożonej macie wylać", "Na przyklejoną płytę RP, **bezpośrednio, bez stosowania gruntu**, wylać")
                if dane.get('substrate') in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
                    if prod_key in ['D 3004', 'D 3004 (bruzdowane)']:
                        if "WAKOL D 3004" in text_to_write:
                            text_to_write = text_to_write.replace("na jastrychach cementowych i betonie po optycznym wyschnięciu **ok. 30 min**", "na jastrychu anhydrytowym **60 minut**")
                        elif "MAPEI Primer G Pro" in text_to_write:
                            text_to_write = text_to_write.replace("**Czas schnięcia 1 godzina**", "**Czas schnięcia: 60 minut**")
                        elif "Uzin PE 350" in text_to_write:
                            text_to_write = text_to_write.replace("**Czas schnięcia: 30–60 minut.**", "**Czas schnięcia: 60 minut.**")
                    elif prod_key == 'D 3055':
                        if "WAKOL D 3055" in text_to_write:
                            text_to_write = text_to_write.replace("**Czas schnięcia ok. 30 min**", "**Czas schnięcia: 2 godziny**")
                        elif "MAPEI Eco Prim T Plus" in text_to_write:
                            text_to_write = text_to_write.replace("**Czas schnięcia ok. 1 godziny**", "**Czas schnięcia: 2 godziny**")
                        elif "Uzin PE 390" in text_to_write:
                            text_to_write = text_to_write.replace("**Czas schnięcia ok. 60 minut**", "**Czas schnięcia: 2 godziny**")
                elif dane.get('substrate') == "strefy mokre" and prod_key == 'Z 625':
                    text_to_write = text_to_write.replace(" - wymieszać ją", " już bez gruntowania. Wymieszać ją")
                    text_to_write = text_to_write.replace("* Wylać masę wyrównawczą", "* Po wykonaniu pasma uszczelniającego zalecamy wylać masę wyrównawczą")
                if prod_key == 'PU 225' and dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
                    pass
                else:
                    rep.write(text_to_write)
        dane['written_texts'].add(prod_key)

    if 'materials' not in dane:
        dane['materials'] = []

    needed_kg = 0
    if custom_kg is not None:
        needed_kg = custom_kg
    else:
        area = dane.get('area_m2')
        if not area: return
        if 'usage_per_mm' in prod:
            thick = dane.get('leveling_thickness')
            if not thick: return
            needed_kg = area * thick * prod['usage_per_mm']
        else:
            usage = prod['usage']
            if is_weak_mass_fleece_case:
                usage = 200
            needed_kg = (area * usage) / 1000.0

    if needed_kg <= 0: return
    sizes = sorted(prod['sizes'], reverse=True)
    unit = prod.get('unit', 'kg')
    price = prod.get('price', 0)
    pkg_size = sizes[0] if sizes else 1

    existing = next((m for m in dane['materials'] if m['name'] == prod['name']), None)
    if existing:
        new_total = round(existing['kg'] + needed_kg, 2)
        new_bought, new_combo = _calc_combo(new_total, sizes, unit)
        existing['kg'] = new_total
        existing['bought_qty'] = new_bought
        existing['combo'] = new_combo
        existing['total_cost'] = new_bought * price
        existing['exact_cost'] = new_total * price
    else:
        bought_qty, combo = _calc_combo(needed_kg, sizes, unit)
        dane['materials'].append({
            'name': prod['name'],
            'kg': round(needed_kg, 2),
            'bought_qty': bought_qty,
            'combo': combo,
            'unit': unit,
            'pkg_size': pkg_size,
            'price_per_unit': price,
            'total_cost': bought_qty * price,
            'exact_cost': needed_kg * price,
        })

def _fmt_pkg(needed, pkg_size, unit):
    real_p = needed / pkg_size if pkg_size else needed
    buy_p = math.ceil(real_p)
    real_str = str(int(real_p)) if real_p == int(real_p) else f"{real_p:.1f}".replace('.', ',')
    if buy_p == 1:
        buy_word = "opakowanie"
    elif buy_p in [2, 3, 4]:
        buy_word = "opakowania"
    else:
        buy_word = "opakowań"
    return f"{real_str} ({buy_p} {buy_word} po {pkg_size} {unit})"

def _kosztorys_line_v2(m):
    unit = m.get('unit', 'kg')
    price = m.get('price_per_unit', 0)
    bought = m['bought_qty']
    cost = bought * price
    combo = m.get('combo', f"{bought} {unit}")
    return f"- {m['name']}: {bought} {unit} ({combo}) x {price:.2f} PLN = **{cost:.2f} PLN**", cost

def render_potrzebne_materialy(dane, rep):
    if not dane.get('area_m2'): return
    if not dane.get('materials'): return
    if not dane.get('include_cost', False): return

    rep.write("\n**Kosztorys materiałowy – pełne opakowania (Netto)**")
    total2 = 0.0
    for m in dane['materials']:
        if m.get('price_per_unit', 0) > 0:
            line, cost = _kosztorys_line_v2(m)
            rep.write(line)
            total2 += cost
        else:
            unit = m.get('unit', 'kg')
            combo = m.get('combo', f"{m['bought_qty']} {unit}")
            rep.write(f"- {m['name']}: {combo} — cena do ustalenia")
    rep.write(f"**RAZEM NETTO: {total2:.2f} PLN**")

def render_calosc_rp(dane, rep):
    is_dry_szpachl = (dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('szpachlowanie_laczen') == "TAK")
    if is_dry_szpachl:
        return
    if dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('needs_levelling') == "TAK":
        return
    if dane.get('whole_rp') == "TAK":
        area = dane.get('area_m2') or 0
        is_rp_leveling = (dane.get('needs_levelling') == "TAK")
        
        has_already_primed = any(p in key for p in ['PU 280', 'PU 235', 'PS 275'] for key in dane.get('written_texts', set()))
        if not has_already_primed:
            write_and_track(dane, rep, 'PU 280 (RP)')
        write_and_track(dane, rep, 'RP 104', custom_kg=area if area > 0 else 0)  # produkt liczony w m² (płyta 0,6 m²)
        write_and_track(dane, rep, 'PU 225')
        
        if is_rp_leveling:
            rep.write("*(Uwaga: Ze względu na technologię montażu z użyciem płyty RP, należy osobno uwzględnić zużycie kleju poliuretanowego pod płytę).*")
            
            flooring_type = dane.get('flooring_type')
            if flooring_type in ["pcv w rolce", "wykładzina dywanowa", "lvt cienkie"]:
                self_lev_key = 'Z 675'
            elif flooring_type == "deska lita":  # Z 625 – deska lita; Z 635 – lity parkiet, mozaika, deska warstwowa, laminat, LVT grube
                self_lev_key = 'Z 625'
            else:
                self_lev_key = 'Z 635'
                
            write_and_track(dane, rep, self_lev_key)
            rep.write("* Po wyschnięciu masy samorozlewnej zalecamy szlif podłoża w celu uzyskania gładkiej powierzchni oraz dokładne odkurzenie.")
            dane['skip_standard_leveling'] = True
        else:
            rep.write("*(Uwaga: Ze względu na technologię montażu z użyciem płyty RP, należy osobno uwzględnić zużycie kleju poliuretanowego pod płytę oraz osobno kleju do przyklejenia okładziny).*")

def render_calosc_flizelina(dane, rep):
    is_dry_szpachl = (dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('szpachlowanie_laczen') == "TAK")
    if is_dry_szpachl:
        return
    if dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('needs_levelling') == "TAK":
        return
    if dane.get('whole_fleece') == "TAK":
        write_and_track(dane, rep, 'EM 140')
        write_and_track(dane, rep, 'PU 225')
        rep.write("*(Uwaga: Ze względu na technologię montażu z użyciem maty flizelinowej, należy osobno uwzględnić zużycie kleju poliuretanowego pod matę oraz osobno kleju do przyklejenia okładziny).*")

def render_calosc_gumokorek(dane, rep):
    is_dry_szpachl = (dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('szpachlowanie_laczen') == "TAK")
    if is_dry_szpachl:
        return
    if dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('needs_levelling') == "TAK":
        return
    if dane.get('cork_rubber_mat') == "TAK":
        write_and_track(dane, rep, 'TS 102')
        write_and_track(dane, rep, 'PU 225')
        rep.write("*(Uwaga: Ze względu na technologię montażu z użyciem maty gumowo-korkowej WAKOL TS 102, należy osobno uwzględnić zużycie kleju poliuretanowego pod matę oraz osobno kleju do przyklejenia okładziny).*")

def render_miejscowa_flizelina(dane, rep):
    is_dry_szpachl = (dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('szpachlowanie_laczen') == "TAK")
    if is_dry_szpachl:
        return
    if dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('needs_levelling') == "TAK":
        return
    if dane.get('local_fleece') == "TAK" and dane.get('local_fleece_m2'):
        m2 = dane['local_fleece_m2']
        reason = dane.get('local_fleece_reason', '')
        reason_str = f" z powodu: **{reason}**" if reason else ""
        fleece_name = PRODUCTS['EM 140']['name']
        glue_name = PRODUCTS['PU 225']['name']
        rep.write(f"* Na zagruntowaną powierzchnię należy miejscowo wkleić matę flizelinową **{fleece_name}** w ilości **{m2} m²**{reason_str} przy użyciu kleju poliuretanowego (zużycie: 1250 g/m²).")
        rep.write("*(Uwaga: W miejscu klejenia maty flizelinowej należy osobno uwzględnić zużycie kleju poliuretanowego pod matę oraz osobno kleju do przyklejenia okładziny).*")
        
        if 'written_texts' not in dane:
            dane['written_texts'] = set()
        dane['written_texts'].add('EM 140')
        
        write_and_track(dane, rep, 'EM 140', custom_kg=m2)
        write_and_track(dane, rep, 'PU 225', custom_kg=m2 * 1.25)

def render_szpachlowanie_laczen(dane, rep):
    is_dry_szpachl = (dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('szpachlowanie_laczen') == "TAK")
    if dane.get('szpachlowanie_laczen') == "TAK" and not is_dry_szpachl:
        rep.write("**b) szpachlowanie łączeń płyt suchego jastrychu:**")
        firma_is_mapei = (dane.get('firma') == "Mapei")
        if firma_is_mapei:
            rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania. Zużycie: ok. 100 g/m² koncentratu.")
        else:
            rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: ok. 75 g/m² koncentratu.")
        write_and_track(dane, rep, 'D 3004 (bruzdowane)')
        
        firma_is_mapei = (dane.get('firma') == "Mapei")
        ratio = 8.0 if firma_is_mapei else 7.0
        
        if firma_is_mapei:
            rep.write(f"* Na zagruntowane łączenia płyt suchego jastrychu nanieść masę szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy) w ilości ok. 1 kg/m² na całą powierzchnię.")
        elif dane.get('firma') == "Uzin":
            rep.write(f"* Na zagruntowane łączenia płyt suchego jastrychu nanieść masę szpachlową **{PRODUCTS['Z 645']['name']}** w ilości ok. 1 kg/m² na całą powierzchnię.")
        else:
            rep.write(f"* Na zagruntowane łączenia płyt suchego jastrychu nanieść masę szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy) w ilości ok. 1 kg/m² na całą powierzchnię.")
            
        area = dane.get('area_m2') or 0
        if area > 0:
            kg_z645 = area * 1.0
            write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645)
            if dane.get('firma') != "Uzin":
                write_and_track(dane, rep, 'D 3060', custom_kg=(kg_z645 / 25.0) * ratio)

def is_very_weak_mass_leveling_error(dane):
    if dane.get('whole_fleece') == "TAK" or dane.get('whole_rp') == "TAK":
        return False
    is_mass = (dane.get('substrate') == "masa samorozlewna" or dane.get('already_levelled') == "TAK")
    return is_mass and dane.get('strength_val') == 1 and dane.get('needs_levelling') == "TAK"

# --- WILGOĆ POD MASĄ (podłoże już wyrównane / masa samorozlewna jako podłoże) ---
UNDER_MASS_OPTIONS = [
    "Usunięcie masy i doprowadzenie podłoża do normatywnej wilgotności",
    "Odczekanie do wyschnięcia podłoża pod masą",
]

def under_mass_error_lines(substrate, action):
    """Treść kardynalnego błędu, gdy podłoże POD masą jest zbyt wilgotne."""
    if substrate == "płyta fundamentowa":
        return ["Brak możliwości montażu okładziny z uwagi na nienormatywny poziom wilgoci płyty fundamentowej pod masą. Konieczność odczekania do wyschnięcia płyty pod masą do normatywnego poziomu wilgoci."]
    if action == UNDER_MASS_OPTIONS[1]:
        return ["Brak możliwości montażu okładziny z uwagi na nienormatywny poziom wilgoci podłoża pod masą. Konieczność odczekania do wyschnięcia podłoża pod masą do normatywnego poziomu wilgoci."]
    lines = ["Brak możliwości montażu okładziny z uwagi na nienormatywny poziom wilgoci pod masą, konieczność usunięcia masy i doprowadzenia do normatywnego poziomu wilgoci."]
    if substrate != "jastrych anhydrytowy":
        lines.append("Ewentualnie, jeśli to możliwe: usunięcie masy i wykonanie bariery przeciwwilgociowej.")
    return lines

def render_under_mass_ui(substrate, active_id):
    """Komunikat w formularzu, gdy podłoże pod masą jest zbyt wilgotne (dla płyty – bez wyboru)."""
    if substrate != "płyta fundamentowa":
        action = st.radio("Postępowanie z wilgocią pod masą:", UNDER_MASS_OPTIONS, index=0, horizontal=True, key=f"under_mass_action_{active_id}")
    else:
        action = None
    st.error("⚠️ **Kardynalny błąd technologiczny:** " + " ".join(under_mass_error_lines(substrate, action)))

def _is_wet_value(val):
    if isinstance(val, str):
        return "ponadnormatywnie" in val or "mokra" in val or "mokry" in val
    if isinstance(val, (int, float)):
        return val > 2.0
    return False

def is_under_mass_wet(dane):
    """Podłoże pod masą zbyt wilgotne: CM powyżej normy albo (płyta fundamentowa) negatywne badanie KRL."""
    if dane.get('substrate') == "masa samorozlewna":
        return dane.get('podklad_moisture') == "mokry"
    jastrych_moisture = dane.get('jastrych_moisture')
    limit = dane.get('limit', 1.8)
    wet = (jastrych_moisture is not None and jastrych_moisture > limit)
    if dane.get('substrate') == "płyta fundamentowa" and dane.get('emissions_test') == "negatywny":
        wet = True
    return wet

def is_cardinal_moisture_error(dane):
    is_self_leveling = (dane.get('substrate') == "masa samorozlewna" or dane.get('already_levelled') == "TAK")
    moisture = dane.get('moisture')
    if not moisture:
        return False
    if dane.get('already_levelled') == "TAK" or dane.get('substrate') == "masa samorozlewna":
        return _is_wet_value(moisture) or is_under_mass_wet(dane)
    return is_self_leveling and _is_wet_value(moisture)

def render_moisture_error(dane, rep, tytul):
    rep.markdown(f"#### **II. Zalecenia techniczne ({tytul})**")
    mass_wet = _is_wet_value(dane.get('moisture'))
    if (dane.get('substrate') == "masa samorozlewna" or dane.get('already_levelled') == "TAK"):
        is_dry_podklad_wet_mass = (mass_wet and not is_under_mass_wet(dane))
    else:
        is_dry_podklad_wet_mass = False

    if is_dry_podklad_wet_mass:
        rep.write("⚠️ **Błąd technologiczny: Brak możliwości montażu okładziny**")
        rep.write("* Brak możliwości montażu okładziny z uwagi na nienormatywny poziom wilgoci w masie. Konieczność doprowadzenia do normatywnego poziomu wilgoci.")
    else:
        rep.write("⚠️ **Kardynalny błąd technologiczny: Brak możliwości montażu okładziny**")
        for line in under_mass_error_lines(dane.get('substrate'), dane.get('under_mass_action')):
            rep.write(f"* {line}")

# --- PODŁOŻE NIESTABILNE (DEMONTAŻ / SKUCIE CAŁOŚCI) – ZAKOŃCZENIE SCENARIUSZA ---
DEMOLITION_STOP_MESSAGES = {
    "drewno": "⚠️ **Podłoże wymaga demontażu.** Po demontażu konieczne jest wyrównanie masą samorozlewną. Brak możliwości klejenia okładziny na niestabilnym podłożu.",
    "plytki": "⚠️ **Konieczność skucia całości płytek.** Po skuciu konieczne jest wyrównanie masą samorozlewną. Brak możliwości klejenia okładziny na niestabilnym podłożu.",
}

def get_demolition_stop_kind(substrate, stable, ceramic_action):
    """Zwraca 'drewno' / 'plytki', gdy scenariusz kończy się na demontażu/skuciu całości, inaczej None."""
    if stable != "NIE":
        return None
    if substrate == "podłoże drewniane (parkiet, deska)":
        return "drewno"
    if substrate == "płytki ceramiczne" and ceramic_action == "Konieczność skucia całości":
        return "plytki"
    return None

def render_demolition_stop(flooring_type, substrate, kind, rep):
    rep.write(f"**a) oględziny optyczne:** Podłoże pod planowaną okładzinę ({flooring_type}) stanowi {substrate}. **Podłoże nie jest stabilnie związane z podkładem.**")
    rep.markdown(f"#### **II. Zalecenia techniczne ({flooring_type})**")
    rep.write("⚠️ **Błąd technologiczny: Brak możliwości klejenia okładziny**")
    if kind == "drewno":
        rep.write("* Podłoże drewniane nie jest stabilnie związane z podkładem – brak możliwości klejenia okładziny na tym podłożu.")
        rep.write("* **Podłoże wymaga demontażu. Po demontażu konieczne jest wyrównanie masą samorozlewną.**")
    else:
        rep.write("* Płytki ceramiczne nie są stabilnie związane z podkładem – brak możliwości klejenia okładziny na tym podłożu.")
        rep.write("* **Konieczność skucia całości płytek. Po skuciu konieczne jest wyrównanie masą samorozlewną.**")

def render_demolition_protocol(nazwa_klienta, miejscowosc, adres, autor, data_badania, flooring_type, substrate, kind, firma):
    st.divider()
    insert_header()
    rep = ReportBuilder()
    rep.write(f"Dotyczy: Protokół z oględzin inwestycji w obiekcie:\nAdres: {adres}, {miejscowosc}\nDla: {nazwa_klienta}\n\nSzanowni Państwo,\n\nW dniu {data_badania.strftime('%d.%m.%Y')} dokonano wstępnych oględzin podłoża przed przyklejeniem okładziny ({flooring_type}).\n\n")
    rep.markdown("#### **I. Oględziny i badania**")
    render_demolition_stop(flooring_type, substrate, kind, rep)
    rep.write("W przypadku jakichkolwiek pytań lub wątpliwości proszę o kontakt pod numerem telefonu: 603 214 218\n\nZ poważaniem,\n\nLoba-Wakol Polska Sp. z o.o.\n" + autor)
    st.markdown(podlinkuj_produkty_wakol(rep.get_markdown()))
    st.divider()
    if EXPORTS_READY:
        safe_adres = adres.replace(' ', '_').replace('/', '_').replace('.', '')
        safe_miejscowosc = miejscowosc.replace(' ', '_').replace('/', '_').replace('.', '')
        safe_klient = nazwa_klienta.replace(' ', '_').replace('/', '_')
        base_filename = f"{safe_adres}_{safe_miejscowosc}_Protokol_{firma}_{safe_klient}_{data_badania.strftime('%d-%m-%Y')}"
        col_d1, col_d2 = st.columns(2)
        with col_d1:
            docx_file = cached_generate_docx(rep.get_markdown(), data_badania.strftime('%d.%m.%Y'), autor, None)
            st.download_button(label="📄 Pobierz jako plik Word (.docx)", data=docx_file, file_name=f"{base_filename}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", use_container_width=True)
        with col_d2:
            pdf_file = cached_generate_pdf(rep.get_markdown(), data_badania.strftime('%d.%m.%Y'), autor, None)
            if pdf_file:
                st.download_button(label="📕 Pobierz jako plik PDF (.pdf)", data=pdf_file, file_name=f"{base_filename}.pdf", mime="application/pdf", use_container_width=True)

def will_use_pu_primer(dane):
    dec = dane.get('decision_after_cure') or ""
    if "bariery" in dec or "barierą" in dec:
        return True
    if dane.get('has_adhesive_residues'):
        return True
    s_val = dane.get('strength_val')
    sub = dane.get('substrate')
    lev = dane.get('needs_levelling')
    thick = dane.get('leveling_thickness') or 0
    if s_val == 2:
        return True
    if s_val == 1:
        if sub in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
            return True
        elif dane.get('firma') != 'Mapei':
            if lev == "TAK" and dane.get('leveling_mesh') == "z siatką":
                return False
            return True
    if s_val in [3, 4] and lev == "NIE":
        return True
    if s_val == 3 and lev == "TAK" and sub in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"] and thick >= 5:
        return True
    return False

def should_skip_d3045(dane):
    skip = (dane.get('leveling_mesh') == "z siatką") or 'D 3080' in dane.get('written_texts', set())
    if (dane.get('substrate') == "masa samorozlewna" or dane.get('already_levelled') == "TAK") and dane.get('strength_val') == 2:
        skip = False
    if dane.get('substrate') in ["podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "płytki ceramiczne"]:
        skip = False
        
    if dane.get('leveling_mesh') == "z siatką":
        is_pu_primer = will_use_pu_primer(dane)
        is_ceramic = (dane.get('substrate') == "płytki ceramiczne")
        is_wood = (dane.get('substrate') == "podłoże drewniane (parkiet, deska)")
        is_osb = (dane.get('substrate') == "podłoże z płyty OSB")
        if is_pu_primer or is_ceramic or is_wood or is_osb:
            skip = False

    # Wyjątek: bariera D 3080 + siatka zaszpachlowana masą z plastyfikatorem → bez mostka D 3045
    if 'D 3080' in dane.get('written_texts', set()) and dane.get('leveling_mesh') == "z siatką":
        skip = True

    return skip

def render_szpachlowanie_po_gruntowaniu(dane, rep):
    if dane.get('szpachlowanie_po_gruntowaniu_printed'):
        return
    is_ps275 = (dane.get('strength_val') == 1 and dane.get('substrate') not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"])
    delay_patching = is_ps275
    if not delay_patching:
        return
    dane['szpachlowanie_po_gruntowaniu_printed'] = True
        
    has_lev = (dane.get('needs_levelling') == "TAK")
    if not has_lev:
        if dane.get('holes') == "TAK" or (dane.get('local_leveling') == "TAK" and dane.get('local_leveling_kg')):
            rep.write("**c) naprawa podłoża (szpachlowanie po gruntowaniu wzmacniającym):**")
        
    if dane.get('holes') == "TAK":
        kg_z645 = None
        if dane.get('holes_width') and dane.get('holes_length') and dane.get('holes_depth'):
            area_h = (dane['holes_width'] / 100.0) * dane['holes_length']
            thick_mm = dane['holes_depth'] * 10.0
            kg_z645 = area_h * thick_mm * 1.6
            
        firma_is_mapei = (dane.get('firma') == "Mapei")
        firma_is_uzin = (dane.get('firma') == "Uzin")
        
        is_ps275 = (dane.get('strength_val') == 1 and dane.get('substrate') not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"])
        if dane.get('holes_use_plasticizer') == "TAK":
            skip_plasticizer = False
        else:
            skip_plasticizer = True
        pfx = "* " if has_lev else "* Na zagruntowane podłoże: "
        w_ubytki = "Ubytki" if has_lev else "ubytki"
        if firma_is_mapei:
            if skip_plasticizer:
                rep.write(f"{pfx}{w_ubytki} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia min. 1h.")
            else:
                rep.write(f"{pfx}{w_ubytki} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** (8 kg na 25 kg masy). Czas schnięcia min. 3h.")
        elif firma_is_uzin:
            rep.write(f"{pfx}{w_ubytki} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
        else:
            if skip_plasticizer:
                rep.write(f"{pfx}{w_ubytki} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia min. 1h.")
            else:
                rep.write(f"{pfx}{w_ubytki} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** (7 litrów na 25 kg masy). Czas schnięcia min. 3h.")
            
        _add_sand = dane.get('holes_depth') and dane['holes_depth'] >= 1.0
        if kg_z645 is not None:
            write_and_track(dane, rep, 'Z 645', custom_kg=kg_z645)
            if _add_sand:
                write_and_track(dane, rep, 'Piasek kwarcowy', custom_kg=kg_z645)
            # Plastyfikator wymieniony w zaleceniach musi trafić też do kosztorysu
            elif dane.get('holes_use_plasticizer') == "TAK" and dane.get('firma') != "Uzin":
                _ratio = 8.0 if dane.get('firma') == "Mapei" else 7.0
                write_and_track(dane, rep, 'D 3060', custom_kg=kg_z645 / 25.0 * _ratio)
                
    if dane.get('local_leveling') == "TAK" and dane.get('local_leveling_kg'):
        details = dane.get('local_leveling_details', '')
        firma_is_mapei = (dane.get('firma') == "Mapei")
        ratio = 8.0 if firma_is_mapei else 7.0
        
        is_ps275 = (dane.get('strength_val') == 1 and dane.get('substrate') not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"])
        if dane.get('local_leveling_use_plasticizer') == "TAK":
            skip_plasticizer = False
        elif dane.get('local_leveling_use_plasticizer') == "NIE":
            skip_plasticizer = True
        else:
            skip_plasticizer = (dane.get('local_leveling_use_plasticizer') == "NIE" or (will_use_pu_primer(dane) and not is_ps275) or dane.get('whole_fleece') == "TAK")
        pfx = "* " if has_lev else "* Na zagruntowane podłoże: "
        w_miejscowe = "Miejscowe" if has_lev else "miejscowe"
        if firma_is_mapei:
            if skip_plasticizer:
                rep.write(f"{pfx}{w_miejscowe} wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia min. 1h.")
            else:
                rep.write(f"{pfx}{w_miejscowe} wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
        elif dane.get('firma') == "Uzin":
            rep.write(f"{pfx}{w_miejscowe} wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
        else:
            if skip_plasticizer:
                rep.write(f"{pfx}{w_miejscowe} wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia min. 1h.")
            else:
                rep.write(f"{pfx}{w_miejscowe} wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
            
        write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=dane['local_leveling_kg'])
        if dane.get('firma') != "Uzin" and not skip_plasticizer:
            bags_local = dane['local_leveling_kg'] / 25.0
            write_and_track(dane, rep, 'D 3060', custom_kg=bags_local * ratio)

def render_wspolne_zalecenia_podloze(dane, rep):
    is_dry_szpachl = (dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('szpachlowanie_laczen') == "TAK")
    is_dry_stabilize = (dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('stabilize_elements') == "TAK")

    rep.write("**a) przygotowanie podłoża:**")
    if dane.get('substrate') == "płyta fundamentowa" and dane.get('emissions_test') == "nie badano":
        rep.write("* Doprowadzenie do normatywnego poziomu wilgoci (weryfikacja badaniem KRL).")
    elif dane.get('already_levelled') == "TAK" and dane.get('moisture') == "ponadnormatywnie wilgotne":
        rep.write("* Doprowadzenie do normatywnego poziomu wilgoci w masie poprzez zapewnienie odpowiednich warunków do schnięcia.")
    if dane.get('requires_demolition'):
        rep.write("* **Demontaż starej okładziny.**")
    if dane.get('partial_tile_removal'):
        rep.write("* **Demontaż niestabilnych elementów podłogi.**")
    if dane['dilatations_obw_ok'] == "NIE":
        rep.write("* Odtworzenie dylatacji obwodowych.")
    if dane['cracks_klaw'] == "TAK":
        rep.write("* Rozbruzdowanie klawiszujących dylatacji pozornych.")
    if dane['cracks_pek'] == "TAK":
        rep.write("* Rozbruzdowanie pęknięć wymagających zespolenia.")
    if dane.get('stabilize_elements') == "TAK" and not is_dry_stabilize:
        rep.write("* Ustabilizowanie elementów jastrychu.")
    
    if dane['substrate'] == "płytki ceramiczne":
        rep.write("* Mechaniczne usunięcie szkliwa płytek poprzez szlif.")
        rep.write("* Sprawdzenie stabilności połączenia płytek z podłożem (głuche elementy skuć i zaszpachlować masą szpachlową).")
    elif dane['substrate'] == "podłoże drewniane (parkiet, deska)":
        rep.write("* **Szlif podłoża** w celu wyrównania i oczyszczenia powierzchni drewnianej.")
    elif dane['substrate'] == "podłoże z płyty OSB":
        rep.write("* **Szlif podłoża** w celu wyrównania i oczyszczenia powierzchni płyty OSB.")
        rep.write("* Sprawdzenie i dokręcenie wkrętów mocujących płyty OSB (łby wkrętów muszą być zagłębione w powierzchni).")
    elif dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)":
        if dane.get('stabilize_elements') == "TAK":
            rep.write("* Sprawdzenie stabilności i prawidłowości montażu płyt suchego jastrychu oraz ich ustabilizowanie.")
            rep.write("* **Szlif podłoża** w celu oczyszczenia powierzchni suchego jastrychu.")
        else:
            rep.write("* **Szlif podłoża** w celu oczyszczenia powierzchni suchego jastrychu.")
            rep.write("* Sprawdzenie stabilności i prawidłowości montażu płyt suchego jastrychu (sklejenie, wkręty).")
        if dane.get('flooring_type') in ["deska warstwowa", "deska lita", "lity parkiet", "mozaika drewniana"]:
            wakol_label = " (wytyczne WAKOL)" if dane.get('firma') not in ["Mapei", "Uzin"] else ""
            rep.write(f"* **Uwaga technologiczna{wakol_label}:** Kierunek układania okładziny drewnianej powinien być **obrócony o 90°** w stosunku do kierunku układania płyt/elementów suchego jastrychu.")
    else:
        is_weak_self_leveling = (dane.get('substrate') == "masa samorozlewna" or dane.get('already_levelled') == "TAK") and (dane.get('strength_val') in [1, 2])
        is_affected_flooring = dane.get('flooring_type') in ["deska warstwowa", "lity parkiet", "deska lita", "mozaika drewniana", "lvt grube z twardym rdzeniem"]
        if is_weak_self_leveling and is_affected_flooring:
            rep.write("* **Wykonać szlif tarczą papierową w celu usunięcia słabej frakcji i poprawy adhezji.**")
        else:
            rep.write("* **Szlif podłoża** w celu usunięcia słabej frakcji i uzyskania porowatej i chłonnej powierzchni.")
        
    rep.write("* Dokładne odkurzenie powierzchni odkurzaczem przemysłowym.")
    if dane.get('substrate') == "strefy mokre":
        rep.write("* **Wykonanie pasma przeciwwilgociowego!**")
    
    if dane['curing_not_done']:
        if dane['is_moisture_neg']:
            if dane['decision_after_cure'] == "osuszanie przed barierą":
                rep.write(f"* **Konieczność przeprowadzenia pełnego procesu wygrzewania podłoża** w celu obniżenia poziomu wilgoci do max. **{dane.get('barrier_max', '2.8')}%**, a następnie wykonanie bariery.")
            else:
                rep.write(f"* **Konieczność przeprowadzenia pełnego procesu wygrzewania podłoża** w celu uzyskania normatywnego poziomu wilgoci **{dane['norm_val_bracket']}**.")
        else:
            rep.write(f"* **Konieczność przeprowadzenia pełnego procesu wygrzewania podłoża** zgodnie z protokołem.")
    elif dane['is_moisture_neg']:
        if dane['decision_after_cure'] == "Wykonanie bariery przeciwwilgociowej":
            # Decyzja o barierze (także przy wygrzanym ogrzewaniu) – bez dodatkowego zalecenia wygrzewania
            rep.write("* Zalecamy wykonanie **bariery przeciwwilgociowej**.")
        elif dane.get('heating_exists') == "TAK":
            rep.write(f"* Zalecamy doprowadzenie do normatywnego poziomu wilgoci **{dane['norm_val_bracket']}** poprzez przeprowadzenie procesu wygrzewania!")
        elif dane['decision_after_cure'] == "osuszanie przed barierą":
            rep.write(f"* Zalecamy doprowadzenie poziomu wilgoci do max. **{dane.get('barrier_max', '2.8')}%** poprzez dalsze osuszanie, a następnie wykonanie bariery przeciwwilgociowej.")
        else:
            dec = dane['decision_after_cure']
            if dec == "Wyłącznie osuszanie jastrychu (brak możliwości wykonania bariery)":
                rep.write(f"* Zalecamy doprowadzenie do normatywnego poziomu wilgoci **{dane['norm_val_bracket']}** poprzez zapewnienie optymalnych warunków do schnięcia!")
            else:
                dec_formatted = dec[0].lower() + dec[1:] if dec else ""
                rep.write(f"* Zalecamy doprowadzenie do normatywnego poziomu wilgoci **{dane['norm_val_bracket']}** poprzez {dec_formatted}!")


    rep.write("**b) naprawa i wzmocnienie podłoża:**")
    if is_dry_szpachl:
        rep.write("**B1. Szpachlowanie łączeń płyt z suchego jastrychu:**")
        firma_is_mapei = (dane.get('firma') == "Mapei")
        if firma_is_mapei:
            rep.write(f"* Podłoże należy zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}** w proporcjach: jedna część koncentratu, jedna część wody. Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania. Zużycie: ok. 100 g/m² koncentratu.")
        else:
            rep.write(f"* Podłoże należy zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}** w proporcjach: jedna część koncentratu, jedna część wody. Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: ok. 75 g/m² koncentratu.")
        
        ratio = 8.0 if firma_is_mapei else 7.0
        if firma_is_mapei:
            rep.write(f"* Na zagruntowane łączenia płyt suchego jastrychu nanieść masę szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy) w ilości ok. 1 kg/m².")
        elif dane.get('firma') == "Uzin":
            rep.write(f"* Na zagruntowane łączenia płyt suchego jastrychu nanieść masę szpachlową **{PRODUCTS['Z 645']['name']}** w ilości ok. 1 kg/m².")
        else:
            rep.write(f"* Na zagruntowane łączenia płyt suchego jastrychu nanieść masę szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy) w ilości ok. 1 kg/m².")
            
        write_and_track(dane, rep, 'D 3004 (bruzdowane)')
        area = dane.get('area_m2') or 0
        if area > 0:
            kg_z645 = area * 1.0
            write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645)
            if dane.get('firma') != "Uzin":
                write_and_track(dane, rep, 'D 3060', custom_kg=(kg_z645 / 25.0) * ratio)
                
        flooring_type = dane.get('flooring_type')
        whole_fleece = dane.get('whole_fleece')
        
        rep.write("**B2. Zastosowanie gruntówki poliuretanowej pod klejenie okładziny:**")
        if dane.get('whole_rp') == "TAK" or (flooring_type == "deska lita" and dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)"):
            write_and_track(dane, rep, 'PU 280 (RP)')
            write_and_track(dane, rep, 'RP 104', custom_kg=area if area > 0 else 0)  # produkt liczony w m² (płyta 0,6 m²)
            write_and_track(dane, rep, 'PU 225')
        elif whole_fleece == "TAK":
            write_and_track(dane, rep, 'PU 280 (1W)')
            write_and_track(dane, rep, 'EM 140')
            write_and_track(dane, rep, 'PU 225')
            rep.write("*(Uwaga: Ze względu na technologię montażu z użyciem maty flizelinowej, należy osobno uwzględnić zużycie kleju poliuretanowego pod matę oraz osobno kleju do przyklejenia okładziny).*")
        else:
            write_and_track(dane, rep, 'PU 280 (1W)')
    if dane.get('substrate') == "płyta fundamentowa" and dane.get('emissions_test') == "nie badano":
        rep.write("Po doprowadzeniu do normatywnego poziomu wilgoci (weryfikacja badaniem KRL) zalecamy:")
    elif dane.get('already_levelled') == "TAK" and dane.get('moisture') == "ponadnormatywnie wilgotne":
        rep.write("Po doprowadzeniu do normatywnego poziomu wilgoci masy zalecamy:")
    elif dane['curing_not_done']:
        if dane['is_moisture_neg']:
            if dane['decision_after_cure'] == "osuszanie przed barierą":
                rep.write(f"Po doprowadzeniu poziomu wilgoci do max. **{dane.get('barrier_max', '2.8')}%** poprzez **przeprowadzenie procesu wygrzewania** zalecamy:")
            else:
                rep.write(f"Po doprowadzeniu do normatywnego poziomu wilgoci **{dane['norm_val_bracket']}** jastrychu poprzez **przeprowadzenie procesu wygrzewania** zalecamy:")
        else:
            rep.write("Po **przeprowadzeniu pełnego procesu wygrzewania** zalecamy:")
    elif dane['needs_drying_action']:
        if dane['decision_after_cure'] == "osuszanie przed barierą":
            rep.write(f"Po doprowadzeniu poziomu wilgoci do max. **{dane.get('barrier_max', '2.8')}%** zalecamy:")
        elif dane['decision_after_cure'] in ["kolejny proces wygrzewania", "przeprowadzenie kolejnego, krótkiego procesu wygrzewania"]:
            rep.write(f"Po doprowadzeniu do normatywnego poziomu wilgoci **{dane['norm_val_bracket']}** poprzez przeprowadzenie kolejnego procesu wygrzewania zalecamy:")
        else:
            rep.write(f"Po doprowadzeniu do normatywnego poziomu wilgoci **{dane['norm_val_bracket']}** zalecamy:")
    
    if dane['cracks_klaw'] == "TAK" or dane['cracks_pek'] == "TAK":
        if dane['strength_val'] == 1 and dane['substrate'] not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
            write_and_track(dane, rep, 'PS 275')
        
        firma_is_mapei = (dane.get('firma') == "Mapei")
        if firma_is_mapei:
            rep.write(f"* Pęknięcia / Klawiszujące dylatacje - zespolić żywicą laną **{PRODUCTS['PS 205']['name']}**. Wymieszaną żywicę wlewać w pęknięcia, nadmiar zgarnąć lub zatrzeć.")
        else:
            rep.write(f"* Pęknięcia / Klawiszujące dylatacje - zespolić żywicą laną **{PRODUCTS['PS 205']['name']}**. Wymieszaną żywicę wlewać w pęknięcia, nadmiar zgarnąć lub zatrzeć.")
            
        total_meters = 0
        if dane['cracks_klaw'] == "TAK":
            total_meters += dane.get('klaw_meters') or 0
        if dane['cracks_pek'] == "TAK":
            total_meters += dane.get('pek_meters') or 0
        if total_meters > 0:
            if firma_is_mapei:
                write_and_track(dane, rep, 'PS 205', custom_kg=total_meters / 7.5)
            else:
                write_and_track(dane, rep, 'PS 205', custom_kg=total_meters / 6.5)

    is_ps275 = (dane.get('strength_val') == 1 and dane.get('substrate') not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"])
    delay_patching = is_ps275

    if dane['holes'] == "TAK" and not delay_patching:
        ubytki_txt = "Ubytki po skuciu" if dane.get('partial_tile_removal') else "Ubytki"
        kg_z645 = None
        if dane.get('holes_width') and dane.get('holes_length') and dane.get('holes_depth'):
            area_h = (dane['holes_width'] / 100.0) * dane['holes_length']
            thick_mm = dane['holes_depth'] * 10.0
            kg_z645 = area_h * thick_mm * 1.6

        firma_is_mapei = (dane.get('firma') == "Mapei")
        firma_is_uzin = (dane.get('firma') == "Uzin")
        if dane.get('holes_depth') and dane['holes_depth'] >= 1.0:
            if kg_z645 is not None: kg_z645 /= 2.0
            if firma_is_mapei:
                rep.write(f"* {ubytki_txt} zaszpachlować masą **{PRODUCTS['Z 645']['name']}** wymieszaną z piaskiem kwarcowym (dodatek 30%). Czas schnięcia przed klejeniem 12 godzin.")
            elif firma_is_uzin:
                depth = dane.get('holes_depth', 0)
                if depth > 3.0:
                    rep.write(f"* ⚠️ Głębokość ubytków ({depth} cm) przekracza maksymalną grubość warstwy **Uzin NC 182** (3 cm). Wymagane warstwowe wypełnienie.")
                rep.write(f"* {ubytki_txt} zaszpachlować masą **{PRODUCTS['Z 645']['name']}** wymieszaną z piaskiem kwarcowym w proporcji 1:1 (maks. grubość warstwy: 3 cm). **Czas schnięcia przed klejeniem: 1,5 godziny.**")
            else:
                rep.write(f"* {ubytki_txt} zaszpachlować masą **{PRODUCTS['Z 645']['name']}** wymieszaną z piaskiem kwarcowym w proporcji 1:1 – czas schnięcia 1 godzina.")
        else:
            if dane.get('holes_use_plasticizer') == "TAK":
                skip_plasticizer = False
            else:
                skip_plasticizer = True
            if firma_is_mapei:
                if skip_plasticizer:
                    rep.write(f"* {ubytki_txt} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia min. 1h.")
                else:
                    rep.write(f"* {ubytki_txt} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** (8 kg na 25 kg masy). Czas schnięcia min. 3h.")
            elif firma_is_uzin:
                rep.write(f"* {ubytki_txt} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
            else:
                if skip_plasticizer:
                    rep.write(f"* {ubytki_txt} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia min. 1h. W razie potrzeby użyć siatki zbrojeniowej {PRODUCTS['AR 150']['name']}.")
                else:
                    rep.write(f"* {ubytki_txt} zaszpachlować masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** (7 litrów na 25 kg masy). Czas schnięcia min. 3h. W razie potrzeby użyć siatki zbrojeniowej {PRODUCTS['AR 150']['name']}.")
        
        _add_sand = dane.get('holes_depth') and dane['holes_depth'] >= 1.0
        if kg_z645 is not None:
            write_and_track(dane, rep, 'Z 645', custom_kg=kg_z645)
            if _add_sand:
                write_and_track(dane, rep, 'Piasek kwarcowy', custom_kg=kg_z645)
            # Plastyfikator wymieniony w zaleceniach musi trafić też do kosztorysu
            elif dane.get('holes_use_plasticizer') == "TAK" and dane.get('firma') != "Uzin":
                _ratio = 8.0 if dane.get('firma') == "Mapei" else 7.0
                write_and_track(dane, rep, 'D 3060', custom_kg=kg_z645 / 25.0 * _ratio)

    if dane.get('local_leveling') == "TAK" and dane.get('local_leveling_kg') and not delay_patching:
        details = dane.get('local_leveling_details', '')
        firma_is_mapei = (dane.get('firma') == "Mapei")
        ratio = 8.0 if firma_is_mapei else 7.0
        
        if dane.get('local_leveling_use_plasticizer') == "TAK":
            skip_plasticizer = False
        elif dane.get('local_leveling_use_plasticizer') == "NIE":
            skip_plasticizer = True
        else:
            skip_plasticizer = (dane.get('local_leveling_use_plasticizer') == "NIE" or (will_use_pu_primer(dane) and not is_ps275) or dane.get('whole_fleece') == "TAK")
        
        if firma_is_mapei:
            if skip_plasticizer:
                rep.write(f"* Miejscowe wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia min. 1h.")
            else:
                rep.write(f"* Miejscowe wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
        elif dane.get('firma') == "Uzin":
            rep.write(f"* Miejscowe wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
        else:
            if skip_plasticizer:
                rep.write(f"* Miejscowe wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia min. 1h.")
            else:
                rep.write(f"* Miejscowe wyrównanie podłoża{details} masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
            
        write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=dane['local_leveling_kg'])
        if dane.get('firma') != "Uzin" and not skip_plasticizer:
            bags_local = dane['local_leveling_kg'] / 25.0
            write_and_track(dane, rep, 'D 3060', custom_kg=bags_local * ratio)

    if dane['heating_exists'] == "TAK" and dane['h_type'] == "elektryczne (powierzchniowe)":
        firma_is_mapei = (dane.get('firma') == "Mapei")
        firma_is_uzin = (dane.get('firma') == "Uzin")
        ratio = 8.0 if firma_is_mapei else 7.0
        
        # 1. Dwukrotne szpachlowanie
        if firma_is_mapei:
            rep.write(f"* **Dwukrotne zaszpachlowanie** instalacji ogrzewania elektrycznego powierzchniowego masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h po każdej warstwie.")
        elif firma_is_uzin:
            rep.write(f"* **Dwukrotne zaszpachlowanie** instalacji ogrzewania elektrycznego powierzchniowego masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny** po każdej warstwie.")
        else:
            rep.write(f"* **Dwukrotne zaszpachlowanie** instalacji ogrzewania elektrycznego powierzchniowego masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h po każdej warstwie.")
            
        area = dane.get('area_m2') or 0
        if area > 0:
            kg_z645_double = area * 4.0
            write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645_double)
            if not firma_is_uzin:
                bags_z645 = math.ceil(kg_z645_double / 25.0)
                write_and_track(dane, rep, 'D 3060', custom_kg=bags_z645 * ratio)
                
        # 2. Wylanie 5 mm masy samorozlewnej
        flooring_type = dane.get('flooring_type')
        if flooring_type in ["pcv w rolce", "wykładzina dywanowa", "lvt cienkie"]:
            self_lev_key = 'Z 675'
        elif flooring_type == "deska lita":  # Z 625 – deska lita; Z 635 – lity parkiet, mozaika, deska warstwowa, laminat, LVT grube
            self_lev_key = 'Z 625'
        else:
            self_lev_key = 'Z 635'
            
        rep.write(f"* Na zaszpachlowane podłoże wylać masę samopoziomującą **{PRODUCTS[self_lev_key]['name']}** o grubości 5 mm.")
        
        usage_per_mm = PRODUCTS[self_lev_key].get('usage_per_mm', 1.5)
        kg_self_lev = area * 5.0 * usage_per_mm
        write_and_track(dane, rep, self_lev_key, custom_kg=kg_self_lev)

    if dane['heating_exists'] == "TAK" and dane['h_type'] == "bruzdowane":
        if dane['bruzdowane_wybor'] == "masa samorozlewna":
            if dane.get('firma') == "Uzin":
                rep.write("* Rowki po frezowaniu i ułożeniu rur należy dokładnie odkurzyć, a następnie zalać dwuskładnikową żywicą epoksydową **Uzin KR 417** zmieszaną z pyłem z frezowania lub suchym piaskiem kwarcowym (zużycie płynnej żywicy ok. 1,5 - 2,5 kg/m²).")
                rep.write(f"* Całą powierzchnię zagruntować błyskawicznym gruntem sczepnym **{PRODUCTS['D 3045']['name']}** (zużycie ok. 100 - 150 g/m²).")
                rep.write(f"* Na przygotowanym podłożu należy rozłożyć matę zbrojącą z włókna szklanego **Uzin RR 201** na całej powierzchni z zachowaniem zakładów 5 cm.")
                rep.write(f"* Na rozłożonej macie wylać cementową masę samopoziomującą premium **{PRODUCTS['Z 625']['name']}** o grubości min. 5 mm (zużycie suchej mieszanki ok. 7,5 kg/m²).")
                
                area = dane.get('area_m2') or 0
                if area > 0:
                    write_and_track(dane, rep, 'KR 417')
                    write_and_track(dane, rep, 'D 3045')
                    write_and_track(dane, rep, 'RR 201')
                    write_and_track(dane, rep, 'Z 625', custom_kg=area * 5 * 1.5)
            else:
                firma_is_mapei = (dane.get('firma') == "Mapei")
                ratio = 8.0 if firma_is_mapei else 7.0
                
                if firma_is_mapei:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania. Zużycie: ok. 100 g/m² koncentratu.")
                else:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: ok. 75 g/m² koncentratu.")
                write_and_track(dane, rep, 'D 3004 (bruzdowane)')
                
                if firma_is_mapei:
                    rep.write(f"* Na tak przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
                else:
                    rep.write(f"* Na tak przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
                
                area = dane.get('area_m2') or 0
                if area > 0:
                    write_and_track(dane, rep, 'AR 150', custom_kg=area)
                    kg_z645_bruzdowane = area * 2.0
                    write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645_bruzdowane)
                    bags_z645 = math.ceil(kg_z645_bruzdowane / 25.0)
                    write_and_track(dane, rep, 'D 3060', custom_kg=bags_z645 * ratio)
                write_and_track(dane, rep, 'Z 635', custom_kg=area * 5 * 1.5)
        elif dane['bruzdowane_wybor'] == "płyta poliestrowa":
            area = dane.get('area_m2') or 0
            write_and_track(dane, rep, 'PU 280 (RP)')
            write_and_track(dane, rep, 'Płyta poliestrowa', custom_kg=area if area > 0 else 0)  # produkt liczony w m² (płyta 0,6 m²)
            write_and_track(dane, rep, 'PU 225')

def render_strefy_mokre_po_gruntowce(dane, rep):
    if dane['substrate'] == "strefy mokre":
        rep.write("* **Wykonanie pasma uszczelniającego.**")
        if dane.get('needs_levelling') == "TAK":
            area = dane.get('area_m2') or 0
            thick = dane.get('leveling_thickness') or 3
            write_and_track(dane, rep, 'Z 625', custom_kg=area * thick * PRODUCTS['Z 625'].get('usage_per_mm', 1.6) if area > 0 else None)

def render_wspolna_chemia(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        return True
    used_d3004 = False
    if dane.get('szpachlowanie_laczen') == "TAK":
        return False
    if (dane.get('h_type') == "bruzdowane" and dane.get('bruzdowane_wybor')) or (dane.get('h_type') == "elektryczne (powierzchniowe)" and dane.get('heating_exists') == "TAK"):
        return True # Pomijamy standardową chemię, obsłużona w naprawie podłoża

    if dane['substrate'] in ["płytki ceramiczne", "podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB"]:
        return False

    is_mass_substrate = (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK")
    if is_mass_substrate and dane.get('strength_val') in [3, 4, 5]:
        # Nowa masa wylewana na istniejącą masę C20 / C25 / C30 → zawsze grunt D 3004
        write_and_track(dane, rep, 'D 3004')
        return True

    if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)" and dane.get('needs_levelling') == "NIE":
        firma_is_mapei = (dane.get('firma') == "Mapei")
        if firma_is_mapei:
            rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania. Zużycie: ok. 100 g/m² koncentratu.")
        else:
            rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: ok. 75 g/m² koncentratu.")
        write_and_track(dane, rep, 'D 3004 (bruzdowane)')
        used_d3004 = True
        return used_d3004

    if dane['decision_after_cure'] in ["Wykonanie bariery przeciwwilgociowej", "osuszanie przed barierą"]:
        if dane['strength_val'] == 1 and dane['substrate'] not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
            write_and_track(dane, rep, 'PS 275')
            render_szpachlowanie_po_gruntowaniu(dane, rep)
        if dane['substrate'] == "płyta fundamentowa" and not dane.get('is_moisture_neg'):
            # Sucha płyta fundamentowa – bariera zawsze, z uwagi na funkcję i grubość płyty
            if dane['strength_val'] <= 2:
                rep.write("* Z uwagi na funkcję i grubość płyty fundamentowej zalecamy wykonanie **bariery przeciwwilgociowej**.")
                write_and_track(dane, rep, 'PU 235 (Bariera)')
            else:
                write_and_track(dane, rep, 'PU 280 (Bariera Płyta)')
        elif dane['substrate'] in ["jastrych cementowy", "płyta fundamentowa"] and dane['needs_levelling'] == "TAK" and dane.get('firma') == "Wakol" and dane.get('strength_val', 3) >= 3:
            write_and_track(dane, rep, 'D 3080')
        elif dane['strength_val'] <= 2:
            # Słabe podłoże (wytrzymałość 2): bariera PU 235; od wytrzymałości 3: PU 280
            write_and_track(dane, rep, 'PU 235 (Bariera)')
        else:
            write_and_track(dane, rep, 'PU 280 (Bariera)')
    elif not dane['decision_after_cure'] or "Wykonanie" not in str(dane['decision_after_cure']):
        if dane.get('has_adhesive_residues'):
            write_and_track(dane, rep, 'PU 280 (1W)')
            return False
        if dane['needs_levelling'] == "TAK":
            if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)":
                firma_is_mapei = (dane.get('firma') == "Mapei")
                if firma_is_mapei:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania. Zużycie: ok. 100 g/m² koncentratu.")
                else:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: ok. 75 g/m² koncentratu.")
                write_and_track(dane, rep, 'D 3004 (bruzdowane)')
                used_d3004 = True
            elif dane['strength_val'] in [3, 4, 5]:
                if dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"] and dane['leveling_thickness'] and dane['leveling_thickness'] >= 5:  # anhydryt + masa od 5 mm: obowiązkowo PU 280
                    write_and_track(dane, rep, 'PU 280 (1W)')
                else:
                    write_and_track(dane, rep, 'D 3004')
                    used_d3004 = True
            else:
                if dane['strength_val'] == 1:
                    if (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK"):
                        write_and_track(dane, rep, 'PU 280 (1W)')
                    elif dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]: write_and_track(dane, rep, 'PU 235 (1W)')
                    else:
                        write_and_track(dane, rep, 'PS 275')
                        render_szpachlowanie_po_gruntowaniu(dane, rep)
                        if dane.get('firma') != 'Mapei':
                            write_and_track(dane, rep, 'PU 280 (1W)')
                elif dane['strength_val'] == 2: write_and_track(dane, rep, 'PU 280 (1W)')
        else:
            if dane['strength_val'] == 1:
                if dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]: write_and_track(dane, rep, 'PU 235 (1W)')
                else:
                    write_and_track(dane, rep, 'PS 275')
                    render_szpachlowanie_po_gruntowaniu(dane, rep)
            elif dane['strength_val'] == 2: write_and_track(dane, rep, 'PU 235 (1W)')
            elif dane['strength_val'] in [3, 4]: write_and_track(dane, rep, 'PU 280 (1W)')
    return used_d3004

def render_chemia_deska_warstwowa(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        return True
    used_d3004 = False
    if dane.get('szpachlowanie_laczen') == "TAK":
        return False
    if (dane.get('h_type') == "bruzdowane" and dane.get('bruzdowane_wybor')) or (dane.get('h_type') == "elektryczne (powierzchniowe)" and dane.get('heating_exists') == "TAK"):
        return True

    if dane['substrate'] in ["płytki ceramiczne", "podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB"]:
        return False

    is_weak_self_leveling = (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK") and dane['strength_val'] in [1, 2] and dane.get('needs_levelling') == "NIE"
    if is_weak_self_leveling:
        if dane.get('whole_rp') == "TAK":
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie płyty odsprzęgającej RP, a następnie montaż okładziny na płytę RP.**")
        elif dane.get('cork_rubber_mat') == "TAK":
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie maty gumowo-korkowej, a następnie montaż okładziny na tę matę.**")
        else:
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie maty flizelinowej, a następnie montaż okładziny na flizelinę.**")
        write_and_track(dane, rep, 'PU 280 (1W)')
        return False

    if dane['decision_after_cure'] in ["Wykonanie bariery przeciwwilgociowej", "osuszanie przed barierą"]:
        if dane['strength_val'] == 1 and dane['substrate'] not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
            write_and_track(dane, rep, 'PS 275')
            render_szpachlowanie_po_gruntowaniu(dane, rep)
        if dane['substrate'] == "płyta fundamentowa" and not dane.get('is_moisture_neg'):
            # Sucha płyta fundamentowa – bariera zawsze, z uwagi na funkcję i grubość płyty
            if dane['strength_val'] <= 2:
                rep.write("* Z uwagi na funkcję i grubość płyty fundamentowej zalecamy wykonanie **bariery przeciwwilgociowej**.")
                write_and_track(dane, rep, 'PU 235 (Bariera)')
            else:
                write_and_track(dane, rep, 'PU 280 (Bariera Płyta)')
        elif dane['substrate'] in ["jastrych cementowy", "płyta fundamentowa"] and dane['needs_levelling'] == "TAK" and dane.get('firma') == "Wakol" and dane.get('strength_val', 3) >= 3:
            write_and_track(dane, rep, 'D 3080')
        elif dane['strength_val'] <= 2:
            # Słabe podłoże (wytrzymałość 2): bariera PU 235; od wytrzymałości 3: PU 280
            write_and_track(dane, rep, 'PU 235 (Bariera)')
        else:
            write_and_track(dane, rep, 'PU 280 (Bariera)')
    elif not dane['decision_after_cure'] or "Wykonanie" not in str(dane['decision_after_cure']) and "barierą" not in str(dane['decision_after_cure']):
        if dane.get('has_adhesive_residues'):
            write_and_track(dane, rep, 'PU 280 (1W)')
            return False
        if dane['needs_levelling'] == "TAK":
            if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)":
                firma_is_mapei = (dane.get('firma') == "Mapei")
                if firma_is_mapei:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania. Zużycie: ok. 100 g/m² koncentratu.")
                else:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: ok. 75 g/m² koncentratu.")
                write_and_track(dane, rep, 'D 3004 (bruzdowane)')
                used_d3004 = True
            elif dane['strength_val'] in [3, 4, 5]:
                if dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"] and dane['leveling_thickness'] and dane['leveling_thickness'] >= 5:  # anhydryt + masa od 5 mm: obowiązkowo PU 280
                    write_and_track(dane, rep, 'PU 280 (1W)')
                else:
                    write_and_track(dane, rep, 'D 3004')
                    used_d3004 = True
            elif dane['strength_val'] == 2:
                write_and_track(dane, rep, 'PU 280 (1W)')
            elif dane['strength_val'] == 1:
                if (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK"):
                    write_and_track(dane, rep, 'PU 280 (1W)')
                elif dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]: write_and_track(dane, rep, 'PU 235 (1W)')
                else:
                    write_and_track(dane, rep, 'PS 275')
                    render_szpachlowanie_po_gruntowaniu(dane, rep)
                    if dane.get('firma') != 'Mapei':
                        if dane.get('leveling_mesh') != "z siatką":
                            write_and_track(dane, rep, 'PU 280 (1W)')
        else:
            if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)":
                write_and_track(dane, rep, 'PU 280 (1W)')
            elif dane['strength_val'] == 1:
                if dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]: write_and_track(dane, rep, 'PU 235 (1W)')
                else:
                    write_and_track(dane, rep, 'PS 275')
                    render_szpachlowanie_po_gruntowaniu(dane, rep)
            elif dane['strength_val'] == 2: write_and_track(dane, rep, 'PU 235 (1W)')
            elif dane['strength_val'] == 3: write_and_track(dane, rep, 'PU 280 (1W)')
            elif dane['strength_val'] in [4, 5]: write_and_track(dane, rep, 'D 3055')
    return used_d3004

def render_chemia_deska_lita(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        return True
    used_d3004 = False
    if dane.get('szpachlowanie_laczen') == "TAK":
        return False
    if (dane.get('h_type') == "bruzdowane" and dane.get('bruzdowane_wybor')) or (dane.get('h_type') == "elektryczne (powierzchniowe)" and dane.get('heating_exists') == "TAK"):
        return True

    if dane['substrate'] in ["płytki ceramiczne", "podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB"]:
        return False

    if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)" and dane.get('needs_levelling') != "TAK":
        area = dane.get('area_m2') or 0
        write_and_track(dane, rep, 'PU 280 (RP)')
        write_and_track(dane, rep, 'RP 104', custom_kg=area if area > 0 else 0)  # produkt liczony w m² (płyta 0,6 m²)
        write_and_track(dane, rep, 'PU 225')
        return False

    is_weak_self_leveling = (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK") and dane['strength_val'] in [1, 2] and dane.get('needs_levelling') == "NIE"
    if is_weak_self_leveling:
        if dane.get('whole_rp') == "TAK":
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie płyty odsprzęgającej RP, a następnie montaż okładziny na płytę RP.**")
        elif dane.get('cork_rubber_mat') == "TAK":
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie maty gumowo-korkowej, a następnie montaż okładziny na tę matę.**")
        else:
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie maty flizelinowej, a następnie montaż okładziny na flizelinę.**")
        write_and_track(dane, rep, 'PU 280 (1W)')
        return False

    if dane['decision_after_cure'] in ["Wykonanie bariery przeciwwilgociowej", "osuszanie przed barierą"]:
        if dane['strength_val'] == 1 and dane['substrate'] not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
            write_and_track(dane, rep, 'PS 275')
            render_szpachlowanie_po_gruntowaniu(dane, rep)
        if dane['substrate'] == "płyta fundamentowa" and not dane.get('is_moisture_neg'):
            # Sucha płyta fundamentowa – bariera zawsze, z uwagi na funkcję i grubość płyty
            if dane['strength_val'] <= 2:
                rep.write("* Z uwagi na funkcję i grubość płyty fundamentowej zalecamy wykonanie **bariery przeciwwilgociowej**.")
                write_and_track(dane, rep, 'PU 235 (Bariera)')
            else:
                write_and_track(dane, rep, 'PU 280 (Bariera Płyta)')
        elif dane['substrate'] in ["jastrych cementowy", "płyta fundamentowa"] and dane['needs_levelling'] == "TAK" and dane.get('firma') == "Wakol" and dane.get('strength_val', 3) >= 3:
            write_and_track(dane, rep, 'D 3080')
        elif dane['strength_val'] <= 2:
            # Słabe podłoże (wytrzymałość 2): bariera PU 235; od wytrzymałości 3: PU 280
            write_and_track(dane, rep, 'PU 235 (Bariera)')
        else:
            write_and_track(dane, rep, 'PU 280 (Bariera)')
    elif not dane['decision_after_cure'] or "Wykonanie" not in str(dane['decision_after_cure']) and "barierą" not in str(dane['decision_after_cure']):
        if dane.get('has_adhesive_residues'):
            write_and_track(dane, rep, 'PU 280 (1W)')
            return False
        if dane['needs_levelling'] == "TAK":
            if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)":
                firma_is_mapei = (dane.get('firma') == "Mapei")
                if firma_is_mapei:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania. Zużycie: ok. 100 g/m² koncentratu.")
                else:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: ok. 75 g/m² koncentratu.")
                write_and_track(dane, rep, 'D 3004 (bruzdowane)')
                used_d3004 = True
            elif dane['strength_val'] in [3, 4, 5]:
                if dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"] and dane['leveling_thickness'] and dane['leveling_thickness'] >= 5:  # anhydryt + masa od 5 mm: obowiązkowo PU 280
                    write_and_track(dane, rep, 'PU 280 (1W)')
                else:
                    write_and_track(dane, rep, 'D 3004')
                    used_d3004 = True
            else:
                if dane['strength_val'] == 1:
                    if (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK"):
                        write_and_track(dane, rep, 'PU 280 (1W)')
                    elif dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]: write_and_track(dane, rep, 'PU 235 (1W)')
                    else:
                        write_and_track(dane, rep, 'PS 275')
                        render_szpachlowanie_po_gruntowaniu(dane, rep)
                        if dane.get('firma') != 'Mapei':
                            if dane.get('leveling_mesh') != "z siatką":
                                write_and_track(dane, rep, 'PU 280 (1W)')
                elif dane['strength_val'] == 2: write_and_track(dane, rep, 'PU 280 (1W)')
        else:
            if dane['strength_val'] == 1:
                if dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]: write_and_track(dane, rep, 'PU 235 (1W)')
                else:
                    write_and_track(dane, rep, 'PS 275')
                    render_szpachlowanie_po_gruntowaniu(dane, rep)
            elif dane['strength_val'] == 2: write_and_track(dane, rep, 'PU 235 (1W)')
            elif dane['strength_val'] in [3, 4]: write_and_track(dane, rep, 'PU 280 (1W)')
            elif dane['strength_val'] == 5: write_and_track(dane, rep, 'D 3055')
    return used_d3004

# --- SEKCJA: DESKA WARSTWOWA ---
def generate_report_deska_warstwowa(dane, rep):
    if dane.get('substrate') == "suchy jastrych (knauf, fermacell itp.)" and dane.get('flooring_type') == "lity parkiet" and dane.get('needs_levelling') != "TAK":  # przy wylaniu masy (z siatką) RP/flizelina niepotrzebne
        if dane.get('parkiet_pattern') == "na dziko (okrętowy / dziki)":
            dane['whole_rp'] = "TAK"
            dane['whole_fleece'] = "NIE"
        else:
            if dane.get('whole_rp') != "TAK":
                dane['whole_fleece'] = "TAK"
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        dane['skip_standard_leveling'] = True
    if is_very_weak_mass_leveling_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        if dane['flooring_type'] == "deska warstwowa":
            tytul = "Deska Warstwowa"
        elif dane['flooring_type'] == "lity parkiet":
            tytul = "Lity Parkiet"
        elif dane['flooring_type'] == "mozaika drewniana":
            tytul = "Mozaika Drewniana"
        elif dane['flooring_type'] == "lvt cienkie":
            tytul = "LVT Cienkie"
        elif dane['flooring_type'] == "lvt grube z twardym rdzeniem":
            tytul = "LVT Grube z twardym rdzeniem"
        elif dane['flooring_type'] == "pcv w rolce":
            tytul = "PCV w rolce"
        elif dane['flooring_type'] == "wykładzina dywanowa":
            tytul = "Wykładzina dywanowa"
        else:
            tytul = "Podłoga laminowana"
        rep.markdown(f"#### **II. Zalecenia techniczne ({tytul})**")
        rep.write("⚠️ **Kardynalny błąd technologiczny: Brak możliwości wylania masy samopoziomującej**")
        rep.write("* Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy.")
        return

    if (dane.get('substrate') == 'masa samorozlewna' or dane.get('already_levelled') == 'TAK') and dane.get('strength_val') == 2 and dane.get('needs_levelling') == 'TAK':
        dane['leveling_mesh'] = 'z siatką'
    if is_cardinal_moisture_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        if dane['flooring_type'] == "deska warstwowa":
            tytul = "Deska Warstwowa"
        elif dane['flooring_type'] == "lity parkiet":
            tytul = "Lity Parkiet"
        elif dane['flooring_type'] == "mozaika drewniana":
            tytul = "Mozaika Drewniana"
        else:
            tytul = "Podłoga laminowana"
        render_moisture_error(dane, rep, tytul)
        return

    render_wspolne_dane_optyczne(dane, rep)
    
    if dane['flooring_type'] == "deska warstwowa":
        nazwa_okladziny, tytul_sekcji = "podłogę drewnianą", "Deska Warstwowa"
    elif dane['flooring_type'] == "lity parkiet":
        nazwa_okladziny, tytul_sekcji = "lity parkiet", "Lity Parkiet"
    elif dane['flooring_type'] == "mozaika drewniana":
        nazwa_okladziny, tytul_sekcji = "mozaikę drewnianą", "Mozaika Drewniana"
    else:
        nazwa_okladziny, tytul_sekcji = "podłogę laminowaną", "Podłoga laminowana"
    
    if dane['substrate'] == "jastrych cementowy":
        rep.write(f"**Aby bezpiecznie kleić {nazwa_okladziny} na jastrychu cementowym, jego wytrzymałość na ścinanie musi wynosić między 1,5 a 2,0 N/mm², a wilgotność nie może przekraczać 1,8% CM (z ogrzewaniem podłogowym – maks. 1,5% CM).**")
    elif dane['substrate'] == "jastrych anhydrytowy":
        rep.write(f"**Aby bezpiecznie kleić {nazwa_okladziny} na jastrychu anhydrytowym zgodnie z wytycznymi ITB, jego wytrzymałość na ścinanie musi wynosić 2,0 N/mm², a wilgotność nie może przekraczać 0,5% CM (z ogrzewaniem podłogowym – maks. 0,3% CM).**")
    
    rep.markdown(f"#### **II. Zalecenia techniczne ({tytul_sekcji})**")
    
    render_wspolne_zalecenia_podloze(dane, rep)
    used_d3004 = render_chemia_deska_warstwowa(dane, rep)
    render_szpachlowanie_laczen(dane, rep)
    render_strefy_mokre_po_gruntowce(dane, rep)
    render_szpachlowanie_po_gruntowaniu(dane, rep)

    if dane['needs_levelling'] == "TAK" and not dane.get('skip_standard_leveling') and dane.get('bruzdowane_wybor') != "masa samorozlewna" and dane['substrate'] != "strefy mokre":
        _skip_d3045 = should_skip_d3045(dane)
        if not used_d3004 and not _skip_d3045:
            write_and_track(dane, rep, 'D 3045')
        if dane.get('leveling_mesh') == "z siatką":
            area = dane.get('area_m2') or 0
            firma_is_mapei = (dane.get('firma') == "Mapei")
            ratio = 8.0 if firma_is_mapei else 7.0
            
            if firma_is_mapei:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
            elif dane.get('firma') == "Uzin":
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
            else:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
                
            if area > 0:
                write_and_track(dane, rep, 'AR 150', custom_kg=area)
                kg_z645_mesh = area * 2.0
                write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645_mesh)
                if dane.get('firma') != "Uzin":
                    write_and_track(dane, rep, 'D 3060', custom_kg=(kg_z645_mesh / 25.0) * ratio)
        write_and_track(dane, rep, 'Z 635')

    _is_lity_parkiet = dane['flooring_type'] == "lity parkiet"
    _is_mozaika = dane['flooring_type'] == "mozaika drewniana"
    _uzin = dane.get('firma') == "Uzin"
    _is_laminated = dane['flooring_type'] == "podłoga laminowana"

    has_decoupling = (dane.get('whole_fleece') == "TAK" or (dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "NIE") or dane.get('cork_rubber_mat') == "TAK")

    render_calosc_rp(dane, rep)
    render_calosc_flizelina(dane, rep)
    render_calosc_gumokorek(dane, rep)
    render_miejscowa_flizelina(dane, rep)

    rep.write("**c) klejenie okładziny:**")
    if has_decoupling:
        rep.write(f"Z uwagi na montaż na macie flizelinowej, płycie RP lub gumokorku, klejenie okładziny należy przeprowadzić przy użyciu dwuskładnikowego kleju poliuretanowego **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    elif _is_laminated and (
        ((dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK") and dane['strength_val'] == 3)
        or (dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"] and dane['strength_val'] == 1)
    ):  # laminat: słabe podłoże wymagałoby kleju elastycznego, a laminat tylko bezprzesuwnie -> brak możliwości klejenia
        rep.write("**Brak możliwości klejenia podłogi laminowanej na tym podłożu.** Z uwagi na niską wytrzymałość podłoża wymagany byłby klej elastyczny, a podłogę laminowaną klei się wyłącznie klejem bezprzesuwnym. Montaż jedynie na pływająco albo klejenie po uzbrojeniu podłoża matą flizelinową lub płytą RP.")
    elif _is_laminated:  # laminat: zawsze klej bezprzesuwny PU 225
        rep.write(f"Podłogę laminowaną klei się wyłącznie klejem bezprzesuwnym. Klejenie okładziny należy przeprowadzić przy użyciu dwuskładnikowego kleju poliuretanowego **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    elif dane['substrate'] == "strefy mokre":
        if dane.get('klej_typ') == "bezprzesuwny":
            rep.write("Z uwagi na montaż w strefie mokrej, mimo wyboru systemu bezprzesuwnego, konieczne jest zastosowanie kleju polimerowego klasy MS 260.")
        if dane.get('needs_levelling') == "TAK":
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        else:
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²) bezpośrednio do pasma uszczelniającego.")
        write_and_track(dane, rep, 'MS 260')
    elif _uzin and _is_lity_parkiet:
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 260')
    elif _uzin and _is_mozaika:
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 260')
    elif dane['substrate'] == "płytki ceramiczne" and dane['needs_levelling'] == "NIE":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu dwuskładnikowego kleju poliuretanowego **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    elif dane['substrate'] == "płyta fundamentowa":
        if dane.get('klej_typ') == "bezprzesuwny":
            rep.write("Z uwagi na montaż na płycie fundamentowej, mimo wyboru systemu bezprzesuwnego, konieczne jest zastosowanie kleju polimerowego klasy MS 260.")
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju polimerowego twardo-elastycznego **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 260')
    elif dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"] and dane['strength_val'] == 1:
        if dane.get('klej_typ') == "bezprzesuwny":
            rep.write("Z uwagi na bardzo słabą wytrzymałość podłoża (gipsowego/suchego), mimo wyboru systemu bezprzesuwnego, konieczne jest zastosowanie kleju elastycznego w celu zminimalizowania naprężeń ścinających.")
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do parkietu **{PRODUCTS['MS 230']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 230')
    elif (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK") and dane['strength_val'] == 3:
        rep.write(f"Z uwagi na umiarkowanie słabą wytrzymałość masy, dedykowanym klejem jest klej elastyczny. Klejenie okładziny należy przeprowadzić przy użyciu kleju do parkietu **{PRODUCTS['MS 230']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 230')
    elif dane.get('klej_typ') == "bezprzesuwny":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do parkietu **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    else:
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do parkietu **{PRODUCTS['MS 230']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 230')

    render_potrzebne_materialy(dane, rep)

# --- SEKCJA: DESKA LITA ---
def generate_report_deska_lita(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        dane['skip_standard_leveling'] = True
    if is_very_weak_mass_leveling_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        if dane['flooring_type'] == "deska warstwowa":
            tytul = "Deska Warstwowa"
        elif dane['flooring_type'] == "lity parkiet":
            tytul = "Lity Parkiet"
        elif dane['flooring_type'] == "mozaika drewniana":
            tytul = "Mozaika Drewniana"
        elif dane['flooring_type'] == "lvt cienkie":
            tytul = "LVT Cienkie"
        elif dane['flooring_type'] == "lvt grube z twardym rdzeniem":
            tytul = "LVT Grube z twardym rdzeniem"
        elif dane['flooring_type'] == "pcv w rolce":
            tytul = "PCV w rolce"
        elif dane['flooring_type'] == "wykładzina dywanowa":
            tytul = "Wykładzina dywanowa"
        else:
            tytul = "Podłoga laminowana"
        rep.markdown(f"#### **II. Zalecenia techniczne ({tytul})**")
        rep.write("⚠️ **Kardynalny błąd technologiczny: Brak możliwości wylania masy samopoziomującej**")
        rep.write("* Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy.")
        return

    if (dane.get('substrate') == 'masa samorozlewna' or dane.get('already_levelled') == 'TAK') and dane.get('strength_val') == 2 and dane.get('needs_levelling') == 'TAK':
        dane['leveling_mesh'] = 'z siatką'
    if is_cardinal_moisture_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        render_moisture_error(dane, rep, "Deska Lita")
        return

    render_wspolne_dane_optyczne(dane, rep)
    if dane['substrate'] == "jastrych cementowy":
        rep.write("**Aby bezpiecznie kleić podłogę drewnianą na jastrychu cementowym, jego wytrzymałość na ścinanie musi wynosić między 1,5 a 2,0 N/mm², a wilgotność nie może przekraczać 1,8% CM (z ogrzewaniem podłogowym – maks. 1,5% CM).**")
    elif dane['substrate'] == "jastrych anhydrytowy":
        rep.write("**Aby bezpiecznie kleić podłogę drewnianą na jastrychu anhydrytowym zgodnie z wytycznymi ITB, jego wytrzymałość na ścinanie musi wynosić 2,0 N/mm², a wilgotność nie może przekraczać 0,5% CM (z ogrzewaniem podłogowym – maks. 0,3% CM).**")
    rep.markdown("#### **II. Zalecenia techniczne (Deska Lita)**")
    render_wspolne_zalecenia_podloze(dane, rep)
    used_d3004 = render_chemia_deska_lita(dane, rep)
    render_szpachlowanie_laczen(dane, rep)
    render_strefy_mokre_po_gruntowce(dane, rep)
    render_calosc_rp(dane, rep)
    render_calosc_flizelina(dane, rep)
    render_calosc_gumokorek(dane, rep)
    render_miejscowa_flizelina(dane, rep)
    render_szpachlowanie_po_gruntowaniu(dane, rep)

    if dane['needs_levelling'] == "TAK" and not dane.get('skip_standard_leveling') and dane.get('bruzdowane_wybor') != "masa samorozlewna" and dane['substrate'] != "strefy mokre":
        _skip_d3045 = should_skip_d3045(dane)
        if not used_d3004 and not _skip_d3045:
            write_and_track(dane, rep, 'D 3045')
        if dane.get('leveling_mesh') == "z siatką":
            area = dane.get('area_m2') or 0
            firma_is_mapei = (dane.get('firma') == "Mapei")
            ratio = 8.0 if firma_is_mapei else 7.0
            
            if firma_is_mapei:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
            elif dane.get('firma') == "Uzin":
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
            else:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
                
            if area > 0:
                write_and_track(dane, rep, 'AR 150', custom_kg=area)
                kg_z645_mesh = area * 2.0
                write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645_mesh)
                if dane.get('firma') != "Uzin":
                    write_and_track(dane, rep, 'D 3060', custom_kg=(kg_z645_mesh / 25.0) * ratio)
        write_and_track(dane, rep, 'Z 625')

    rep.write("**c) klejenie okładziny:**")
    has_uncoupling_mat = (
        dane.get('whole_fleece') == "TAK" or 
        (dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "NIE") or 
        dane.get('cork_rubber_mat') == "TAK"
    )
    if dane['substrate'] == "strefy mokre":
        if dane.get('klej_typ') == "bezprzesuwny":
            rep.write("Z uwagi na montaż w strefie mokrej, mimo wyboru systemu bezprzesuwnego, konieczne jest zastosowanie kleju polimerowego klasy MS 260.")
        if dane.get('needs_levelling') == "TAK":
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        else:
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²) bezpośrednio do pasma uszczelniającego.")
        write_and_track(dane, rep, 'MS 260')
    elif has_uncoupling_mat:
        rep.write(f"Z uwagi na montaż deski litej na podkładzie (macie flizelinowej / płycie RP / macie gumowo-korkowej), klejenie należy przeprowadzić przy użyciu dwuskładnikowego kleju poliuretanowego **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    elif dane['substrate'] == "płytki ceramiczne" and dane['needs_levelling'] == "NIE":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu dwuskładnikowego kleju poliuretanowego **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    elif dane['substrate'] == "płyta fundamentowa":
        if dane.get('klej_typ') == "bezprzesuwny":
            rep.write("Z uwagi na montaż na płycie fundamentowej, mimo wyboru systemu bezprzesuwnego, konieczne jest zastosowanie kleju polimerowego klasy MS 260.")
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju polimerowego twardo-elastycznego **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 260')
    elif dane['substrate'] == "masa samorozlewna" and dane['strength_val'] == 3:
        rep.write(f"Z uwagi na umiarkowanie słabą wytrzymałość masy, dedykowanym klejem jest klej twardo-elastyczny. Klejenie okładziny należy przeprowadzić przy użyciu kleju polimerowego twardo-elastycznego **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 260')
    elif dane['strength_val'] in [1, 2]:
        rep.write(f"Z uwagi na niską wytrzymałość podłoża (po jego wzmocnieniu), klejenie okładziny należy przeprowadzić przy użyciu kleju polimerowego twardo-elastycznego **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²). Użycie kleju poliuretanowego (PU 225) jest tu niedozwolone.")
        write_and_track(dane, rep, 'MS 260')
    elif dane.get('klej_typ') == "bezprzesuwny":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    else:
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju polimerowego twardo-elastycznego **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 260')
    render_potrzebne_materialy(dane, rep)

# --- SEKCJA: LVT CIENKIE ---
def generate_report_lvt_cienkie(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        dane['skip_standard_leveling'] = True
    if is_very_weak_mass_leveling_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        if dane['flooring_type'] == "deska warstwowa":
            tytul = "Deska Warstwowa"
        elif dane['flooring_type'] == "lity parkiet":
            tytul = "Lity Parkiet"
        elif dane['flooring_type'] == "mozaika drewniana":
            tytul = "Mozaika Drewniana"
        elif dane['flooring_type'] == "lvt cienkie":
            tytul = "LVT Cienkie"
        elif dane['flooring_type'] == "lvt grube z twardym rdzeniem":
            tytul = "LVT Grube z twardym rdzeniem"
        elif dane['flooring_type'] == "pcv w rolce":
            tytul = "PCV w rolce"
        elif dane['flooring_type'] == "wykładzina dywanowa":
            tytul = "Wykładzina dywanowa"
        else:
            tytul = "Podłoga laminowana"
        rep.markdown(f"#### **II. Zalecenia techniczne ({tytul})**")
        rep.write("⚠️ **Kardynalny błąd technologiczny: Brak możliwości wylania masy samopoziomującej**")
        rep.write("* Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy.")
        return

    if (dane.get('substrate') == 'masa samorozlewna' or dane.get('already_levelled') == 'TAK') and dane.get('strength_val') == 2 and dane.get('needs_levelling') == 'TAK':
        dane['leveling_mesh'] = 'z siatką'
    if is_cardinal_moisture_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        render_moisture_error(dane, rep, "LVT Cienkie")
        return

    render_wspolne_dane_optyczne(dane, rep)
    rep.markdown("#### **II. Zalecenia techniczne (LVT Cienkie)**")
    
    if (dane.get('already_levelled') == "TAK" or dane.get('substrate') == "masa samorozlewna") and dane.get('needs_levelling') == "NIE":
        rep.write("**a) przygotowanie podłoża:**")
        if dane.get('moisture') == "ponadnormatywnie wilgotne":
            rep.write("* Doprowadzenie do normatywnego poziomu wilgoci w masie poprzez zapewnienie odpowiednich warunków do schnięcia.")
        if dane['curing_not_done']:
            rep.write("* **Konieczność przeprowadzenia pełnego procesu wygrzewania podłoża** zgodnie z protokołem.")
        rep.write("* Szlif podłoża w celu uzyskania gładkiej powierzchni.")
        rep.write("* Dokładne odkurzenie powierzchni odkurzaczem przemysłowym.")
        # Klejenie bezpośrednio na masę (cienkie okładziny): C20 → D 3055 (150 g/m²); C25 i C30 → bez gruntu
        if dane.get('strength_val') == 3:
            write_and_track(dane, rep, 'D 3055')
        rep.write("**b) klejenie okładziny:**")
        if dane.get('moisture') == "ponadnormatywnie wilgotne":
            rep.write("Po doprowadzeniu do normatywnego poziomu wilgoci masy zalecamy:")
        elif dane['curing_not_done']:
            rep.write("Po **przeprowadzeniu pełnego procesu wygrzewania** zalecamy:")
        if dane['substrate'] == "strefy mokre":
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do stref mokrych **{PRODUCTS['MS 552']['name']}** (zużycie: 350 g/m²).")
            write_and_track(dane, rep, 'MS 552')
        else:
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju {PRODUCTS['D 3318']['name']} (szpachla TKB A2, zużycie: 350 g/m²). · Czas wstępnego odparowania: ok. 5 - 10 minut. · Czas układania: ok. 10 minut")
            write_and_track(dane, rep, 'D 3318')
        render_potrzebne_materialy(dane, rep)
        return

    render_wspolne_zalecenia_podloze(dane, rep)
    used_d3004 = render_wspolna_chemia(dane, rep)
    render_szpachlowanie_laczen(dane, rep)
    render_strefy_mokre_po_gruntowce(dane, rep)
    render_calosc_rp(dane, rep)
    render_calosc_flizelina(dane, rep)
    render_calosc_gumokorek(dane, rep)
    render_miejscowa_flizelina(dane, rep)
    render_szpachlowanie_po_gruntowaniu(dane, rep)

    if not dane.get('skip_standard_leveling') and dane.get('bruzdowane_wybor') != "masa samorozlewna" and dane['substrate'] != "strefy mokre":
        is_dry_no_lev = (dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)" and dane.get('needs_levelling') == "NIE")
        if not is_dry_no_lev:
            _skip_d3045 = should_skip_d3045(dane)
            if not used_d3004 and not _skip_d3045:
                write_and_track(dane, rep, 'D 3045')
            if dane.get('leveling_mesh') == "z siatką":
                area = dane.get('area_m2') or 0
                firma_is_mapei = (dane.get('firma') == "Mapei")
                ratio = 8.0 if firma_is_mapei else 7.0
                
                if firma_is_mapei:
                    rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
                elif dane.get('firma') == "Uzin":
                    rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
                else:
                    rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
                    
                if area > 0:
                    write_and_track(dane, rep, 'AR 150', custom_kg=area)
                    kg_z645_mesh = area * 2.0
                    write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645_mesh)
                    if dane.get('firma') != "Uzin":
                        write_and_track(dane, rep, 'D 3060', custom_kg=(kg_z645_mesh / 25.0) * ratio)
            write_and_track(dane, rep, 'Z 675')
            rep.write("* Po wyschnięciu masy samorozlewnej zalecamy szlif podłoża w celu uzyskania gładkiej powierzchni oraz dokładne odkurzenie.")

    rep.write("**c) klejenie okładziny:**")
    if dane['substrate'] == "strefy mokre":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do stref mokrych **{PRODUCTS['MS 552']['name']}** (zużycie: 350 g/m²).")
        write_and_track(dane, rep, 'MS 552')
    else:
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju {PRODUCTS['D 3318']['name']} (szpachla TKB A2, zużycie: 350 g/m²). · Czas wstępnego odparowania: ok. 5 - 10 minut. · Czas układania: ok. 10 minut")
        write_and_track(dane, rep, 'D 3318')
    render_potrzebne_materialy(dane, rep)

# --- SEKCJA: LVT GRUBE ---
def render_chemia_lvt_grube(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        return True
    used_d3004 = False
    if dane.get('szpachlowanie_laczen') == "TAK":
        return False
    if (dane.get('h_type') == "bruzdowane" and dane.get('bruzdowane_wybor')) or (dane.get('h_type') == "elektryczne (powierzchniowe)" and dane.get('heating_exists') == "TAK"):
        return True

    if dane['substrate'] in ["płytki ceramiczne", "podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB"]:
        return False

    is_weak_self_leveling = (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK") and dane['strength_val'] in [1, 2] and dane.get('needs_levelling') == "NIE"
    if is_weak_self_leveling:
        if dane.get('whole_rp') == "TAK":
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie płyty odsprzęgającej RP, a następnie montaż okładziny na płytę RP.**")
        elif dane.get('cork_rubber_mat') == "TAK":
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie maty gumowo-korkowej, a następnie montaż okładziny na tę matę.**")
        else:
            rep.write("**UWAGA: Z uwagi na niską wytrzymałość masy samopoziomującej, jedyną opcją montażu jest zagruntowanie podłoża, przyklejenie maty flizelinowej, a następnie montaż okładziny na flizelinę.**")
        write_and_track(dane, rep, 'PU 280 (1W)')
        return False

    if dane['decision_after_cure'] in ["Wykonanie bariery przeciwwilgociowej", "osuszanie przed barierą"]:
        if dane['strength_val'] == 1 and dane['substrate'] not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
            write_and_track(dane, rep, 'PS 275')
            render_szpachlowanie_po_gruntowaniu(dane, rep)
        if dane['substrate'] == "płyta fundamentowa" and not dane.get('is_moisture_neg'):
            # Sucha płyta fundamentowa – bariera zawsze, z uwagi na funkcję i grubość płyty
            if dane['strength_val'] <= 2:
                rep.write("* Z uwagi na funkcję i grubość płyty fundamentowej zalecamy wykonanie **bariery przeciwwilgociowej**.")
                write_and_track(dane, rep, 'PU 235 (Bariera)')
            else:
                write_and_track(dane, rep, 'PU 280 (Bariera Płyta)')
        elif dane['substrate'] in ["jastrych cementowy", "płyta fundamentowa"] and dane['needs_levelling'] == "TAK" and dane.get('firma') == "Wakol" and dane.get('strength_val', 3) >= 3:
            write_and_track(dane, rep, 'D 3080')
        elif dane['strength_val'] <= 2:
            # Słabe podłoże (wytrzymałość 2): bariera PU 235; od wytrzymałości 3: PU 280
            write_and_track(dane, rep, 'PU 235 (Bariera)')
        else:
            write_and_track(dane, rep, 'PU 280 (Bariera)')
    elif not dane['decision_after_cure'] or ("Wykonanie" not in str(dane['decision_after_cure']) and "barierą" not in str(dane['decision_after_cure'])):
        if dane.get('has_adhesive_residues'):
            write_and_track(dane, rep, 'PU 280 (1W)')
            return False
        if dane['needs_levelling'] == "TAK":
            if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)":
                firma_is_mapei = (dane.get('firma') == "Mapei")
                if firma_is_mapei:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania. Zużycie: ok. 100 g/m² koncentratu.")
                else:
                    rep.write(f"* Podłoże zagruntować koncentratem gruntówki dyspersyjnej **{PRODUCTS['D 3004']['name']}**. Proporcje mieszania: 1 część koncentratu + 1 część wody; Czas schnięcia: 1h. Sposób nanoszenia: wałek do gruntowania microfazer. Zużycie: ok. 75 g/m² koncentratu.")
                write_and_track(dane, rep, 'D 3004 (bruzdowane)')
                used_d3004 = True
            elif dane['strength_val'] in [3, 4, 5]:
                if dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"] and dane['leveling_thickness'] and dane['leveling_thickness'] >= 5:  # anhydryt + masa od 5 mm: obowiązkowo PU 280
                    write_and_track(dane, rep, 'PU 280 (1W)')
                else:
                    write_and_track(dane, rep, 'D 3004')
                    used_d3004 = True
            elif dane['strength_val'] == 2:
                write_and_track(dane, rep, 'PU 280 (1W)')
            elif dane['strength_val'] == 1:
                if (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK"):
                    write_and_track(dane, rep, 'PU 280 (1W)')
                elif dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]: write_and_track(dane, rep, 'PU 235 (1W)')
                else:
                    write_and_track(dane, rep, 'PS 275')
                    render_szpachlowanie_po_gruntowaniu(dane, rep)
                    if dane.get('firma') != 'Mapei':
                        if dane.get('leveling_mesh') != "z siatką":
                            write_and_track(dane, rep, 'PU 280 (1W)')
        else:
            if dane['substrate'] == "suchy jastrych (knauf, fermacell itp.)":
                write_and_track(dane, rep, 'PU 280 (1W)')
            elif (dane['substrate'] == "masa samorozlewna" or dane.get('already_levelled') == "TAK") and dane['strength_val'] == 3:
                write_and_track(dane, rep, 'PU 280 (1W)')
            elif dane['strength_val'] in [3, 4, 5]:
                write_and_track(dane, rep, 'D 3055')
            elif dane['strength_val'] in [1, 2]:
                if dane['substrate'] in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"] and dane['strength_val'] == 1:
                    write_and_track(dane, rep, 'PU 235 (1W)')
                elif dane['strength_val'] == 1:
                    # Bardzo słabe podłoże – zawsze PS 275 (jak przy okładzinach drewnianych)
                    write_and_track(dane, rep, 'PS 275')
                    render_szpachlowanie_po_gruntowaniu(dane, rep)
                else:
                    write_and_track(dane, rep, 'PU 280 (1W)')
    return used_d3004

def generate_report_lvt_grube(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        dane['skip_standard_leveling'] = True
    if is_very_weak_mass_leveling_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        if dane['flooring_type'] == "deska warstwowa":
            tytul = "Deska Warstwowa"
        elif dane['flooring_type'] == "lity parkiet":
            tytul = "Lity Parkiet"
        elif dane['flooring_type'] == "mozaika drewniana":
            tytul = "Mozaika Drewniana"
        elif dane['flooring_type'] == "lvt cienkie":
            tytul = "LVT Cienkie"
        elif dane['flooring_type'] == "lvt grube z twardym rdzeniem":
            tytul = "LVT Grube z twardym rdzeniem"
        elif dane['flooring_type'] == "pcv w rolce":
            tytul = "PCV w rolce"
        elif dane['flooring_type'] == "wykładzina dywanowa":
            tytul = "Wykładzina dywanowa"
        else:
            tytul = "Podłoga laminowana"
        rep.markdown(f"#### **II. Zalecenia techniczne ({tytul})**")
        rep.write("⚠️ **Kardynalny błąd technologiczny: Brak możliwości wylania masy samopoziomującej**")
        rep.write("* Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy.")
        return

    if (dane.get('substrate') == 'masa samorozlewna' or dane.get('already_levelled') == 'TAK') and dane.get('strength_val') == 2 and dane.get('needs_levelling') == 'TAK':
        dane['leveling_mesh'] = 'z siatką'
    if is_cardinal_moisture_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        render_moisture_error(dane, rep, "LVT Grube z twardym rdzeniem")
        return

    render_wspolne_dane_optyczne(dane, rep)
    rep.markdown("#### **II. Zalecenia techniczne (LVT Grube z twardym rdzeniem)**")
    render_wspolne_zalecenia_podloze(dane, rep)
    used_d3004 = render_chemia_lvt_grube(dane, rep)
    render_szpachlowanie_laczen(dane, rep)
    render_strefy_mokre_po_gruntowce(dane, rep)
    render_calosc_rp(dane, rep)
    render_calosc_flizelina(dane, rep)
    render_calosc_gumokorek(dane, rep)
    render_miejscowa_flizelina(dane, rep)
    render_szpachlowanie_po_gruntowaniu(dane, rep)

    if dane['needs_levelling'] == "TAK" and not dane.get('skip_standard_leveling') and dane.get('bruzdowane_wybor') != "masa samorozlewna" and dane['substrate'] != "strefy mokre":
        _skip_d3045 = should_skip_d3045(dane)
        if not used_d3004 and not _skip_d3045:
            write_and_track(dane, rep, 'D 3045')
        if dane.get('leveling_mesh') == "z siatką":
            area = dane.get('area_m2') or 0
            firma_is_mapei = (dane.get('firma') == "Mapei")
            ratio = 8.0 if firma_is_mapei else 7.0
            
            if firma_is_mapei:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
            elif dane.get('firma') == "Uzin":
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
            else:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
                
            if area > 0:
                write_and_track(dane, rep, 'AR 150', custom_kg=area)
                kg_z645_mesh = area * 2.0
                write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645_mesh)
                if dane.get('firma') != "Uzin":
                    write_and_track(dane, rep, 'D 3060', custom_kg=(kg_z645_mesh / 25.0) * ratio)
        write_and_track(dane, rep, 'Z 635')  # LVT grube: masa Z 635

    has_decoupling = (dane.get('whole_fleece') == "TAK" or (dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "NIE") or dane.get('cork_rubber_mat') == "TAK")
    bottom_type = dane.get('lvt_bottom_type', '')

    rep.write("**c) klejenie okładziny:**")
    if has_decoupling:
        rep.write(f"Z uwagi na montaż na macie flizelinowej, płycie RP lub gumokorku, klejenie okładziny należy przeprowadzić przy użyciu dwuskładnikowego kleju poliuretanowego **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    elif dane['substrate'] == "strefy mokre":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do stref mokrych **{PRODUCTS['MS 552']['name']}** (zużycie: 350 g/m²).")
        write_and_track(dane, rep, 'MS 552')
    elif bottom_type == "Winyl na piankowym spodzie":
        rep.write("**Brak możliwości klejenia tego typu okładziny; montaż jedynie na pływająco.**")
    elif dane['substrate'] == "płytki ceramiczne" and dane['needs_levelling'] == "NIE":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu dwuskładnikowego kleju poliuretanowego **{PRODUCTS['PU 225']['name']}** (szpachla B11, zużycie: 1250 g/m²).")
        write_and_track(dane, rep, 'PU 225')
    elif dane['substrate'] == "płyta fundamentowa" and dane['needs_levelling'] == "NIE":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju polimerowego twardo-elastycznego **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 260')
    elif dane['needs_levelling'] == "TAK" or dane['substrate'] == "masa samorozlewna":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B3, zużycie: 900 g/m²).")
        write_and_track(dane, rep, 'MS 260 (B5 masa)')
    elif dane['substrate'] == "jastrych cementowy":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B11, zużycie: 1150 g/m²).")
        write_and_track(dane, rep, 'MS 260 (B11 cement)')
    else:
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju **{PRODUCTS['MS 260']['name']}** (szpachla B13, zużycie: 1350 g/m²).")
        write_and_track(dane, rep, 'MS 260')
    render_potrzebne_materialy(dane, rep)

# --- SEKCJA: PCV W ROLCE ---
def generate_report_pcv_w_rolce(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        dane['skip_standard_leveling'] = True
    if is_very_weak_mass_leveling_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        if dane['flooring_type'] == "deska warstwowa":
            tytul = "Deska Warstwowa"
        elif dane['flooring_type'] == "lity parkiet":
            tytul = "Lity Parkiet"
        elif dane['flooring_type'] == "mozaika drewniana":
            tytul = "Mozaika Drewniana"
        elif dane['flooring_type'] == "lvt cienkie":
            tytul = "LVT Cienkie"
        elif dane['flooring_type'] == "lvt grube z twardym rdzeniem":
            tytul = "LVT Grube z twardym rdzeniem"
        elif dane['flooring_type'] == "pcv w rolce":
            tytul = "PCV w rolce"
        elif dane['flooring_type'] == "wykładzina dywanowa":
            tytul = "Wykładzina dywanowa"
        else:
            tytul = "Podłoga laminowana"
        rep.markdown(f"#### **II. Zalecenia techniczne ({tytul})**")
        rep.write("⚠️ **Kardynalny błąd technologiczny: Brak możliwości wylania masy samopoziomującej**")
        rep.write("* Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy.")
        return

    if (dane.get('substrate') == 'masa samorozlewna' or dane.get('already_levelled') == 'TAK') and dane.get('strength_val') == 2 and dane.get('needs_levelling') == 'TAK':
        dane['leveling_mesh'] = 'z siatką'
    if is_cardinal_moisture_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        render_moisture_error(dane, rep, "PCV w rolce")
        return
    if not dane.get('forced_by_heating') and dane['needs_levelling'] == "NIE" and dane['already_levelled'] == "NIE" and dane.get('szpachlowanie_laczen') != "TAK" and dane['substrate'] not in ["suchy jastrych (knauf, fermacell itp.)", "masa samorozlewna"]:
        rep.error("BŁĄD: Pod okładzinę PCV w rolce wymagane jest wyrównanie podłoża. Proszę uzupełnić Punkt 4/4a wywiadu technicznego (zaznaczyć wylanie masy lub wcześniejsze wyrównanie).")
        return
        
    render_wspolne_dane_optyczne(dane, rep)
    rep.markdown("#### **II. Zalecenia techniczne (PCV w rolce)**")
    
    if (dane.get('already_levelled') == "TAK" or dane.get('substrate') == "masa samorozlewna") and dane.get('needs_levelling') == "NIE":
        rep.write("**a) przygotowanie podłoża:**")
        if dane.get('moisture') == "ponadnormatywnie wilgotne":
            rep.write("* Doprowadzenie do normatywnego poziomu wilgoci w masie poprzez zapewnienie odpowiednich warunków do schnięcia.")
        if dane['curing_not_done']:
            rep.write("* **Konieczność przeprowadzenia pełnego procesu wygrzewania podłoża** zgodnie z protokołem.")
        rep.write("* Szlif podłoża w celu uzyskania gładkiej powierzchni.")
        rep.write("* Dokładne odkurzenie powierzchni odkurzaczem przemysłowym.")
        # Klejenie bezpośrednio na masę (cienkie okładziny): C20 → D 3055 (150 g/m²); C25 i C30 → bez gruntu
        if dane.get('strength_val') == 3:
            write_and_track(dane, rep, 'D 3055')
        rep.write("**b) klejenie okładziny PCV:**")
        if dane.get('moisture') == "ponadnormatywnie wilgotne":
            rep.write("Po doprowadzeniu do normatywnego poziomu wilgoci masy zalecamy:")
        elif dane['curing_not_done']:
            rep.write("Po **przeprowadzeniu pełnego procesu wygrzewania** zalecamy:")
        if dane['substrate'] == "strefy mokre":
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do stref mokrych **{PRODUCTS['MS 552']['name']}** (zużycie: 350 g/m²).")
            write_and_track(dane, rep, 'MS 552')
        else:
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju {PRODUCTS['D 3307']['name']} (szpachla TKB A2, zużycie: 300 – 330 g/m²). · Czas wstępnego odparowania: ok. 10 - 20 minut. · Czas układania: ok. 15 - 20 minut")
            write_and_track(dane, rep, 'D 3307')
        render_potrzebne_materialy(dane, rep)
        return

    render_wspolne_zalecenia_podloze(dane, rep)
    used_d3004 = render_wspolna_chemia(dane, rep)
    render_szpachlowanie_laczen(dane, rep)
    render_strefy_mokre_po_gruntowce(dane, rep)
    render_calosc_rp(dane, rep)
    render_calosc_flizelina(dane, rep)
    render_calosc_gumokorek(dane, rep)
    render_miejscowa_flizelina(dane, rep)
    render_szpachlowanie_po_gruntowaniu(dane, rep)

    if dane['needs_levelling'] == "TAK" and not dane.get('skip_standard_leveling') and dane.get('bruzdowane_wybor') != "masa samorozlewna" and dane['substrate'] != "strefy mokre":
        _skip_d3045 = should_skip_d3045(dane)
        if not used_d3004 and not _skip_d3045:
            write_and_track(dane, rep, 'D 3045')
        if dane.get('leveling_mesh') == "z siatką":
            area = dane.get('area_m2') or 0
            firma_is_mapei = (dane.get('firma') == "Mapei")
            ratio = 8.0 if firma_is_mapei else 7.0
            
            if firma_is_mapei:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
            elif dane.get('firma') == "Uzin":
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
            else:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
                
            if area > 0:
                write_and_track(dane, rep, 'AR 150', custom_kg=area)
                kg_z645_mesh = area * 2.0
                write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645_mesh)
                if dane.get('firma') != "Uzin":
                    write_and_track(dane, rep, 'D 3060', custom_kg=(kg_z645_mesh / 25.0) * ratio)
        write_and_track(dane, rep, 'Z 675')
        rep.write("* Po wyschnięciu masy samorozlewnej zalecamy szlif podłoża w celu uzyskania gładkiej powierzchni oraz dokładne odkurzenie.")

    rep.write("**c) klejenie okładziny PCV:**")
    if dane['substrate'] == "strefy mokre":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do stref mokrych **{PRODUCTS['MS 552']['name']}** (zużycie: 350 g/m²).")
        write_and_track(dane, rep, 'MS 552')
    else:
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju {PRODUCTS['D 3307']['name']} (szpachla TKB A2, zużycie: 300 – 330 g/m²). · Czas wstępnego odparowania: ok. 10 - 20 minut. · Czas układania: ok. 15 - 20 minut")
        write_and_track(dane, rep, 'D 3307')
    render_potrzebne_materialy(dane, rep)

# --- SEKCJA: WYKŁADZINA DYWANOWA ---
def generate_report_wykladzina_dywanowa(dane, rep):
    if dane.get('whole_rp') == "TAK" and dane.get('needs_levelling') == "TAK":
        dane['skip_standard_leveling'] = True
    if is_very_weak_mass_leveling_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        if dane['flooring_type'] == "deska warstwowa":
            tytul = "Deska Warstwowa"
        elif dane['flooring_type'] == "lity parkiet":
            tytul = "Lity Parkiet"
        elif dane['flooring_type'] == "mozaika drewniana":
            tytul = "Mozaika Drewniana"
        elif dane['flooring_type'] == "lvt cienkie":
            tytul = "LVT Cienkie"
        elif dane['flooring_type'] == "lvt grube z twardym rdzeniem":
            tytul = "LVT Grube z twardym rdzeniem"
        elif dane['flooring_type'] == "pcv w rolce":
            tytul = "PCV w rolce"
        elif dane['flooring_type'] == "wykładzina dywanowa":
            tytul = "Wykładzina dywanowa"
        else:
            tytul = "Podłoga laminowana"
        rep.markdown(f"#### **II. Zalecenia techniczne ({tytul})**")
        rep.write("⚠️ **Kardynalny błąd technologiczny: Brak możliwości wylania masy samopoziomującej**")
        rep.write("* Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy.")
        return

    if (dane.get('substrate') == 'masa samorozlewna' or dane.get('already_levelled') == 'TAK') and dane.get('strength_val') == 2 and dane.get('needs_levelling') == 'TAK':
        dane['leveling_mesh'] = 'z siatką'
    if is_cardinal_moisture_error(dane):
        render_wspolne_dane_optyczne(dane, rep)
        render_moisture_error(dane, rep, "Wykładzina dywanowa")
        return
    if not dane.get('forced_by_heating') and dane['needs_levelling'] == "NIE" and dane['already_levelled'] == "NIE" and dane.get('szpachlowanie_laczen') != "TAK" and dane['substrate'] not in ["suchy jastrych (knauf, fermacell itp.)", "masa samorozlewna"]:
        rep.error("BŁĄD: Pod wykładzinę dywanową wymagane jest wyrównanie podłoża. Proszę uzupełnić Punkt 4/4a wywiadu technicznego (zaznaczyć wylanie masy lub wcześniejsze wyrównanie).")
        return
        
    render_wspolne_dane_optyczne(dane, rep)
    rep.markdown("#### **II. Zalecenia techniczne (Wykładzina dywanowa)**")
    
    if (dane.get('already_levelled') == "TAK" or dane.get('substrate') == "masa samorozlewna") and dane.get('needs_levelling') == "NIE":
        rep.write("**a) przygotowanie podłoża:**")
        if dane.get('moisture') == "ponadnormatywnie wilgotne":
            rep.write("* Doprowadzenie do normatywnego poziomu wilgoci w masie poprzez zapewnienie odpowiednich warunków do schnięcia.")
        if dane['curing_not_done']:
            rep.write("* **Konieczność przeprowadzenia pełnego procesu wygrzewania podłoża** zgodnie z protokołem.")
        rep.write("* Szlif podłoża w celu uzyskania gładkiej powierzchni.")
        rep.write("* Dokładne odkurzenie powierzchni odkurzaczem przemysłowym.")
        # Klejenie bezpośrednio na masę (cienkie okładziny): C20 → D 3055 (150 g/m²); C25 i C30 → bez gruntu
        if dane.get('strength_val') == 3:
            write_and_track(dane, rep, 'D 3055')
        rep.write("**b) klejenie wykładziny tekstylnej:**")
        if dane.get('moisture') == "ponadnormatywnie wilgotne":
            rep.write("Po doprowadzeniu do normatywnego poziomu wilgoci masy zalecamy:")
        elif dane['curing_not_done']:
            rep.write("Po **przeprowadzeniu pełnego procesu wygrzewania** zalecamy:")
        if dane['substrate'] == "strefy mokre":
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do stref mokrych **{PRODUCTS['MS 552']['name']}** (zużycie: 350 g/m²).")
            write_and_track(dane, rep, 'MS 552')
        else:
            rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju {PRODUCTS['D 3308']['name']} (szpachla TKB B1 400-450 g/m²). · Czas wstępnego odparowania: ok. 5-10 minut. · Czas otwarty kleju ok. 10-15 minut")
            write_and_track(dane, rep, 'D 3308')
        render_potrzebne_materialy(dane, rep)
        return

    render_wspolne_zalecenia_podloze(dane, rep)
    used_d3004 = render_wspolna_chemia(dane, rep)
    render_szpachlowanie_laczen(dane, rep)
    render_strefy_mokre_po_gruntowce(dane, rep)
    render_calosc_rp(dane, rep)
    render_calosc_flizelina(dane, rep)
    render_calosc_gumokorek(dane, rep)
    render_miejscowa_flizelina(dane, rep)
    render_szpachlowanie_po_gruntowaniu(dane, rep)

    if dane['needs_levelling'] == "TAK" and not dane.get('skip_standard_leveling') and dane.get('bruzdowane_wybor') != "masa samorozlewna" and dane['substrate'] != "strefy mokre":
        _skip_d3045 = should_skip_d3045(dane)
        if not used_d3004 and not _skip_d3045:
            write_and_track(dane, rep, 'D 3045')
        if dane.get('leveling_mesh') == "z siatką":
            area = dane.get('area_m2') or 0
            firma_is_mapei = (dane.get('firma') == "Mapei")
            ratio = 8.0 if firma_is_mapei else 7.0
            
            if firma_is_mapei:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} kg na 25 kg masy). Czas schnięcia min. 3h.")
            elif dane.get('firma') == "Uzin":
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}**. Czas schnięcia przed klejeniem: **1,5 godziny**.")
            else:
                rep.write(f"* Na przygotowane podłoże należy rozłożyć matę zbrojeniową **{PRODUCTS['AR 150']['name']}** i zaszpachlować ją masą szpachlową **{PRODUCTS['Z 645']['name']}** z dodatkiem plastyfikatora **{PRODUCTS['D 3060']['name']}** ({ratio} litrów na 25 kg masy). Czas schnięcia min. 3h.")
                
            if area > 0:
                write_and_track(dane, rep, 'AR 150', custom_kg=area)
                kg_z645_mesh = area * 2.0
                write_and_track(dane, rep, 'Z 645 (bruzdowane)', custom_kg=kg_z645_mesh)
                if dane.get('firma') != "Uzin":
                    write_and_track(dane, rep, 'D 3060', custom_kg=(kg_z645_mesh / 25.0) * ratio)
        write_and_track(dane, rep, 'Z 675')
        rep.write("* Po wyschnięciu masy samorozlewnej zalecamy szlif podłoża w celu uzyskania gładkiej powierzchni oraz dokładne odkurzenie.")

    rep.write("**c) klejenie wykładziny tekstylnej:**")
    if dane['substrate'] == "strefy mokre":
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju do stref mokrych **{PRODUCTS['MS 552']['name']}** (zużycie: 350 g/m²).")
        write_and_track(dane, rep, 'MS 552')
    else:
        rep.write(f"Klejenie okładziny należy przeprowadzić przy użyciu kleju {PRODUCTS['D 3308']['name']} (szpachla TKB B1 400-450 g/m²). · Czas wstępnego odparowania: ok. 5-10 minut. · Czas otwarty kleju ok. 10-15 minut")
        write_and_track(dane, rep, 'D 3308')
    render_potrzebne_materialy(dane, rep)

# ==========================================
# EXPORT DO DOCX I PDF
# ==========================================
def _add_docx_footer(doc):
    section = doc.sections[0]
    footer = section.footer
    footer.is_linked_to_previous = False

    # Wyczyść element stopki
    ft_elem = footer._element
    for child in list(ft_elem):
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag in ('p', 'tbl', 'sdt'):
            ft_elem.remove(child)

    # Niebieski pasek jako górna ramka paragrafu
    p_border = OxmlElement('w:p')
    pPr_b = OxmlElement('w:pPr')
    pBdr = OxmlElement('w:pBdr')
    top_b = OxmlElement('w:top')
    top_b.set(qn('w:val'), 'single')
    top_b.set(qn('w:sz'), '24')
    top_b.set(qn('w:space'), '4')
    top_b.set(qn('w:color'), '005293')
    pBdr.append(top_b)
    pPr_b.append(pBdr)
    p_border.append(pPr_b)
    ft_elem.append(p_border)

    # Pomocnicze funkcje do budowania XML
    def make_run(text, bold=False, size_half=16, color=None):
        r = OxmlElement('w:r')
        rPr = OxmlElement('w:rPr')
        if bold:
            rPr.append(OxmlElement('w:b'))
        sz = OxmlElement('w:sz')
        sz.set(qn('w:val'), str(size_half))
        rPr.append(sz)
        if color:
            cl = OxmlElement('w:color')
            cl.set(qn('w:val'), color)
            rPr.append(cl)
        r.append(rPr)
        t = OxmlElement('w:t')
        t.text = text
        t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
        r.append(t)
        return r

    # Trzy kolumny przez tabstopy — niezawodne w stopkach Word
    # A4 17cm użytkowe = 9639 twipsów; center=4819, right=9639
    TAB_C = '4819'
    TAB_R = '9639'

    def make_tab_row(left, center, right, is_title=False):
        p = OxmlElement('w:p')
        pPr = OxmlElement('w:pPr')
        
        # Usuń domyślne odstępy akapitu w stopce
        spacing_el = OxmlElement('w:spacing')
        spacing_el.set(qn('w:before'), '0')
        spacing_el.set(qn('w:after'), '0')
        spacing_el.set(qn('w:line'), '240')
        spacing_el.set(qn('w:lineRule'), 'auto')
        pPr.append(spacing_el)
        
        tabs_el = OxmlElement('w:tabs')
        for val, pos in [('center', TAB_C), ('right', TAB_R)]:
            t = OxmlElement('w:tab')
            t.set(qn('w:val'), val)
            t.set(qn('w:pos'), pos)
            tabs_el.append(t)
        pPr.append(tabs_el)
        p.append(pPr)
        sz = 14 if is_title else 16
        col = '005293' if is_title else None
        bd = is_title
        for i, txt in enumerate([left, center, right]):
            if i > 0:
                r_tab = OxmlElement('w:r')
                r_tab.append(OxmlElement('w:tab'))
                p.append(r_tab)
            if txt:
                p.append(make_run(txt, bold=bd, size_half=sz, color=col))
        return p

    footer_rows = [
        ('ZARZĄD',              'ADRES FIRMY',                       'DANE REJESTROWE',  True),
        ('Stephane Moulin',     'ul. Sławęcińska 16, Macierzysz',    'KRS: 0000163623',  False),
        ('Andreas Taddäus Ziobro', '05-850 Ożarów Mazowiecki',       'NIP: 118-13-89-053', False),
        ('biuro@loba-wakol.pl', 'tel.: +48 22 436 24 20',            'REGON: 013285030', False),
        ('',                    'fax: +48 22 436 24 21',             '',                 False),
    ]
    for left, center, right, is_title in footer_rows:
        ft_elem.append(make_tab_row(left, center, right, is_title))

    ft_elem.append(OxmlElement('w:p'))

def _add_docx_header(doc, data_badania_str='', autor_str=''):
    from docx.shared import Inches, Cm, Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    import os

    section = doc.sections[0]
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(4.5)
    section.left_margin = Cm(2.0)
    section.right_margin = Cm(2.0)

    # Pusty nagłówek Word na wszystkich stronach (brak miejsca na nagłówek)
    hdr = section.header
    hdr_el = hdr._element
    for child in list(hdr_el):
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag in ('p', 'tbl', 'sdt'):
            hdr_el.remove(child)
    hdr_el.append(OxmlElement('w:p'))

    # Logo + dane firmy jako tabela w TREŚCI dokumentu (pierwsza strona naturalnie)
    tbl = doc.add_table(rows=1, cols=2)
    tbl_el = tbl._tbl
    tbl_pr = tbl_el.find(qn('w:tblPr'))
    if tbl_pr is None:
        tbl_pr = OxmlElement('w:tblPr')
        tbl_el.insert(0, tbl_pr)
    tbl_bdr = OxmlElement('w:tblBorders')
    for bn in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
        b = OxmlElement(f'w:{bn}')
        b.set(qn('w:val'), 'none')
        tbl_bdr.append(b)
    tbl_pr.append(tbl_bdr)

    left_cell = tbl.rows[0].cells[0]
    right_cell = tbl.rows[0].cells[1]

    # Lewa komórka: logo
    para_logo = left_cell.paragraphs[0]
    para_logo.alignment = WD_ALIGN_PARAGRAPH.LEFT
    para_logo.paragraph_format.space_before = Pt(0)
    para_logo.paragraph_format.space_after = Pt(0)
    if os.path.exists('loba_wakol_logo.png'):
        try:
            para_logo.add_run().add_picture('loba_wakol_logo.png', width=Inches(3.5))
        except:
            pass

    # Prawa komórka: dane firmy
    info_lines = [
        ('Loba-Wakol Polska Sp. z o.o.', True, 14),
        ('ul. Sławęcińska 16, Macierzysz', False, 9),
        ('05-850 Ożarów Mazowiecki', False, 9),
        (f'data: {data_badania_str}', False, 9),
        (f'autor: {autor_str}', False, 9),
        ('tel.: +48 22 436 24 20  |  fax: +48 22 436 24 21', False, 9),
        ('biuro@loba-wakol.pl', False, 9),
    ]
    para = right_cell.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    para.paragraph_format.space_before = Pt(0)
    para.paragraph_format.space_after = Pt(0)
    para.paragraph_format.line_spacing = 1.0
    
    for i, (text, bold, size) in enumerate(info_lines):
        if i > 0:
            para.add_run('\n')
        run = para.add_run(text)
        run.bold = bold
        run.font.size = Pt(size)
        if bold:
            run.font.color.rgb = RGBColor(0x00, 0x52, 0x93)

    # Niebieski separator po tabeli nagłówka
    sep = doc.add_paragraph()
    sep_pPr = sep._p.get_or_add_pPr()
    sep_bdr = OxmlElement('w:pBdr')
    bot = OxmlElement('w:bottom')
    bot.set(qn('w:val'), 'single')
    bot.set(qn('w:sz'), '12')
    bot.set(qn('w:space'), '4')
    bot.set(qn('w:color'), '005293')
    sep_bdr.append(bot)
    sep_pPr.append(sep_bdr)

def compress_image(img_data, max_width=800):
    try:
        from PIL import Image
        import io
        img = Image.open(io.BytesIO(img_data))
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        if img.width > max_width:
            ratio = max_width / float(img.width)
            new_height = int((float(img.height) * float(ratio)))
            # Użycie LANCZOS dla nowszych wersji PIL, lub ANTIALIAS dla starszych
            try:
                resample = Image.Resampling.LANCZOS
            except AttributeError:
                resample = Image.ANTIALIAS
            img = img.resize((max_width, new_height), resample)
        out_bio = io.BytesIO()
        img.save(out_bio, format="JPEG", quality=75, optimize=True)
        return out_bio.getvalue()
    except ImportError:
        import streamlit as st
        st.warning("Brak biblioteki Pillow (PIL). Zdjęcia nie będą kompresowane.")
        return img_data
    except Exception as e:
        return img_data

def generate_docx(md_text, data_badania_str='', autor_str='', images=None):
    doc = Document()
    # Usuń domyślny pusty paragraf
    for p in list(doc.paragraphs):
        p._element.getparent().remove(p._element)

    # Nagłówek (logo + dane firmy) jako treść — PRZED resztą
    _add_docx_header(doc, data_badania_str, autor_str)

    for line in md_text.split('\n\n'):
        line = line.strip()
        if not line: continue
        
        is_small = False
        if line.startswith('<small>') and line.endswith('</small>'):
            is_small = True
            line = line.replace('<small>', '').replace('</small>', '')

        if line.startswith('#### '):
            p = doc.add_heading(level=2)
            _add_runs(p, line.replace('#### ', ''))
        elif line.startswith('### '):
            p = doc.add_heading(level=1)
            _add_runs(p, line.replace('### ', ''))
        elif line.startswith('* ') or line.startswith('- '):
            p = doc.add_paragraph(style='List Bullet')
            _add_runs(p, line[2:])
            if is_small:
                from docx.shared import Pt
                for r in p.runs:
                    r.font.size = Pt(8.5)
        else:
            p = doc.add_paragraph()
            _add_runs(p, line)
            if is_small:
                from docx.shared import Pt
                for r in p.runs:
                    r.font.size = Pt(8.5)

    if images:
        has_images = any(len(img_list) > 0 for img_list in images.values())
        if has_images:
            doc.add_page_break()
            p_attach = doc.add_heading(level=1)
            _add_runs(p_attach, "ZAŁĄCZNIKI ZDJĘCIOWE")
            
            from docx.shared import Inches
            for category, img_list in images.items():
                if img_list:
                    p_cat = doc.add_heading(level=2)
                    _add_runs(p_cat, category)
                    
                    for img in img_list:
                        try:
                            img.seek(0)
                            img_data = compress_image(img.read())
                            p_img = doc.add_paragraph()
                            from docx.enum.text import WD_ALIGN_PARAGRAPH
                            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            run = p_img.add_run()
                            run.add_picture(io.BytesIO(img_data), width=Inches(5.0))
                        except Exception as e:
                            doc.add_paragraph(f"[Błąd ładowania zdjęcia: {e}]")

    _add_docx_footer(doc)
    bio = io.BytesIO()
    doc.save(bio)
    return bio.getvalue()

def _add_runs(p, text):
    parts = text.split('**')
    for i, part in enumerate(parts):
        run = p.add_run(part)
        if i % 2 != 0:
            run.bold = True

class WakolPDF(FPDF):
    def __init__(self, data_badania_str, autor_str):
        super().__init__()
        self.data_badania_str = data_badania_str
        self.autor_str = autor_str

    def header(self):
        if self.page_no() == 1:
            try:
                import os
                if os.path.exists('loba_wakol_logo.png'):
                    self.image('loba_wakol_logo.png', x=10, y=8, w=90)
            except:
                pass
            try:
                self.set_font('Arial', 'B', 16)
            except:
                pass
            self.cell(0, 10, 'Loba-Wakol Polska Sp. z o.o.', ln=True, align='R')
            try:
                self.set_font('Arial', '', 9)
            except:
                pass
            label_x = 140
            value_x = 155
            
            def print_row(lbl, val):
                self.set_x(label_x)
                self.cell(15, 4, lbl)
                self.set_x(value_x)
                self.cell(0, 4, val, ln=True)

            print_row("adres:", "Sławęcińska 16, Macierzysz")
            print_row("", "05-850 Ożarów Mazowiecki")
            print_row("data:", self.data_badania_str)
            print_row("autor:", self.autor_str)
            print_row("telefon:", "+48 22 436 24 20")
            print_row("telefax:", "+48 22 436 24 21")
            print_row("e-mail:", "biuro@loba-wakol.pl")
            print_row("strona:", f"{self.page_no()} z {{nb}}")
            self.set_y(60)
        else:
            try:
                self.set_font('Arial', '', 9)
            except:
                pass
            self.cell(0, 10, f"strona {self.page_no()} z {{nb}}", ln=True, align='L')
            self.set_y(20)

    def footer(self):
        footer_y = -32
        try:
            self.set_font('Arial', '', 7)
        except:
            pass

        # Niebieska linia
        self.set_y(footer_y)
        self.set_draw_color(0, 82, 147)
        self.set_line_width(0.8)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(2)

        col1_x = 10
        col2_x = 75
        col3_x = 150
        row_y = self.get_y()

        # Kolumna 1: ZARZĄD
        try: self.set_font('Arial', 'B', 6)
        except: pass
        self.set_xy(col1_x, row_y); self.cell(60, 3, "ZARZĄD", ln=True)
        try: self.set_font('Arial', '', 7)
        except: pass
        self.set_x(col1_x); self.cell(60, 3, "Stephane Moulin", ln=True)
        self.set_x(col1_x); self.cell(60, 3, "Andreas Taddaeus Ziobro", ln=True)
        self.set_x(col1_x); self.cell(60, 3, "biuro@loba-wakol.pl", ln=True)

        # Kolumna 2: ADRES FIRMY
        try: self.set_font('Arial', 'B', 6)
        except: pass
        self.set_xy(col2_x, row_y); self.cell(70, 3, "ADRES FIRMY", ln=True)
        try: self.set_font('Arial', '', 7)
        except: pass
        self.set_x(col2_x); self.cell(70, 3, "ul. Slawecinska 16, Macierzysz", ln=True)
        self.set_x(col2_x); self.cell(70, 3, "05-850 Ozarow Mazowiecki", ln=True)
        self.set_x(col2_x); self.cell(70, 3, "tel.: +48 22 436 24 20 | fax: +48 22 436 24 21", ln=True)

        # Kolumna 3: DANE REJESTROWE
        try: self.set_font('Arial', 'B', 6)
        except: pass
        self.set_xy(col3_x, row_y); self.cell(50, 3, "DANE REJESTROWE", ln=True)
        try: self.set_font('Arial', '', 7)
        except: pass
        self.set_x(col3_x); self.cell(50, 3, "KRS: 0000163623", ln=True)
        self.set_x(col3_x); self.cell(50, 3, "NIP: 118-13-89-053", ln=True)
        self.set_x(col3_x); self.cell(50, 3, "REGON: 013285030", ln=True)
        
        try:
            import urllib.request
            if not __import__('os').path.exists('wakol_logo.png'):
                urllib.request.urlretrieve('https://www.wakol.com/fileadmin/templates/images/wakol_logo.png', 'wakol_logo.png')
            self.image('wakol_logo.png', x=160, y=-25, w=35)
        except:
            pass

def generate_pdf(md_text, data_badania_str, autor_str, images=None):
    pdf = WakolPDF(data_badania_str, autor_str)
    pdf.alias_nb_pages()
    import os
    try:
        if os.path.exists(r'C:\Windows\Fonts\arial.ttf'):
            pdf.add_font('Arial', '', r'C:\Windows\Fonts\arial.ttf')
            pdf.add_font('Arial', 'B', r'C:\Windows\Fonts\arialbd.ttf')
        elif os.path.exists('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
            pdf.add_font('Arial', '', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
            pdf.add_font('Arial', 'B', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
        else:
            # Download a very reliable font source (Google Fonts - Roboto)
            import urllib.request
            url_reg = 'https://github.com/googlefonts/roboto/raw/main/src/hinted/Roboto-Regular.ttf'
            url_bold = 'https://github.com/googlefonts/roboto/raw/main/src/hinted/Roboto-Bold.ttf'
            if not os.path.exists('Roboto-Regular.ttf'):
                urllib.request.urlretrieve(url_reg, 'Roboto-Regular.ttf')
            if not os.path.exists('Roboto-Bold.ttf'):
                urllib.request.urlretrieve(url_bold, 'Roboto-Bold.ttf')
            pdf.add_font('Arial', '', 'Roboto-Regular.ttf')
            pdf.add_font('Arial', 'B', 'Roboto-Bold.ttf')
        pdf.set_font('Arial', size=11)
    except Exception as e:
        import streamlit as st
        st.error(f"Błąd ładowania czcionki: {str(e)}")
        pdf.set_font('helvetica', size=11)
        
    pdf.set_auto_page_break(auto=True, margin=38)
    pdf.add_page()
    for line in md_text.split('\n\n'):
        line = line.strip()
        if not line: continue
        
        # Proste parsowanie nagłówków
        if line.startswith('#### '):
            pdf.set_font(pdf.font_family, 'B', 14)
            line = line.replace('#### ', '').replace('**', '')
            pdf.multi_cell(0, 8, txt=line)
            pdf.set_font(pdf.font_family, '', 11)
        elif line.startswith('### '):
            pdf.set_font(pdf.font_family, 'B', 16)
            line = line.replace('### ', '').replace('**', '')
            pdf.multi_cell(0, 10, txt=line)
            pdf.set_font(pdf.font_family, '', 11)
        else:
            is_small = False
            if line.startswith('<small>') and line.endswith('</small>'):
                is_small = True
                line = line.replace('<small>', '').replace('</small>', '')
                pdf.set_font(pdf.font_family, '', 8)
            
            # Ręczna obsługa pogrubień dla FPDF
            if '**' in line:
                try:
                    pdf.multi_cell(0, 6, txt=line, markdown=True)
                except TypeError:
                    pdf.multi_cell(0, 6, txt=line.replace('**', ''))
            else:
                pdf.multi_cell(0, 6, txt=line)
                
            if is_small:
                pdf.set_font(pdf.font_family, '', 11)
        pdf.ln(2)
        
    if images:
        has_images = any(len(img_list) > 0 for img_list in images.values())
        if has_images:
            pdf.add_page()
            pdf.set_font(pdf.font_family, 'B', 16)
            pdf.multi_cell(0, 10, txt="ZAŁĄCZNIKI ZDJĘCIOWE")
            pdf.ln(5)
            
            import tempfile
            import os
            for category, img_list in images.items():
                if img_list:
                    pdf.set_font(pdf.font_family, 'B', 14)
                    pdf.multi_cell(0, 8, txt=category)
                    pdf.ln(2)
                    
                    for img in img_list:
                        try:
                            img.seek(0)
                            img_data = compress_image(img.read())
                            
                            with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
                                tmp.write(img_data)
                                tmp_path = tmp.name
                                
                            pdf.image(tmp_path, w=130)
                            pdf.ln(5)
                            os.remove(tmp_path)
                        except Exception as e:
                            pdf.set_font(pdf.font_family, '', 11)
                            pdf.multi_cell(0, 6, txt=f"[Błąd ładowania zdjęcia: {e}]")
                            pdf.ln(2)

    output = pdf.output(dest='S')
    if type(output) is str:
        return output.encode('latin-1')
    return bytes(output)

# --- PRZYSPIESZENIE: pliki Word/PDF generowane raz, a nie przy każdym kliknięciu ---
def _klucz_zdjec(images):
    import hashlib
    if not images:
        return ()
    klucz = []
    for kat, lista in images.items():
        for img in (lista or []):
            try:
                dane = img.getvalue() if hasattr(img, "getvalue") else None
                if dane is None:
                    img.seek(0); dane = img.read(); img.seek(0)
                klucz.append((kat, hashlib.md5(dane).hexdigest()))
            except Exception:
                klucz.append((kat, id(img)))
    return tuple(klucz)

def _dokument_z_pamieci(rodzaj, funkcja, md_text, data_str, autor_str, images=None):
    klucz = (rodzaj, md_text, data_str, autor_str, _klucz_zdjec(images))
    pamiec = st.session_state.setdefault("_pamiec_dokumentow", {})
    if klucz not in pamiec:
        if len(pamiec) > 8:
            pamiec.clear()
        pamiec[klucz] = funkcja(md_text, data_str, autor_str, images)
    return pamiec[klucz]

def cached_generate_docx(md_text, data_str='', autor_str='', images=None):
    return _dokument_z_pamieci("docx", generate_docx, md_text, data_str, autor_str, images)

def cached_generate_pdf(md_text, data_str, autor_str, images=None):
    return _dokument_z_pamieci("pdf", generate_pdf, md_text, data_str, autor_str, images)

def render_wersja_pro(nazwa_klienta, miejscowosc, adres, autor, data_badania):
    st.markdown("### 🛠️ Wersja PRO - Ręczny Kreator Protokołu")
    
    pro_okladzina = st.text_input("Nazwa okładziny docelowej (do wydruku):", placeholder="np. deska lita, podłoga warstwowa, PCV...")
    pro_area = st.number_input("Powierzchnia inwestycji (m²):", min_value=0.0, step=1.0, format="%.1f", value=None)
    
    st.write("#### 1. Opis protokołu")
    opis_pro = st.text_area("Opis sytuacji / uwagi techniczne:", height=150, placeholder="Wpisz opis stanu podłoża, warunków, uwag technicznych...")

    st.write("#### 2. Czynności przygotowawcze")
    czynnosci = st.text_area("Wpisz czynności (np. Szlifowanie, odkurzanie, nacinanie pęknięć):", height=100)

    st.write("#### 3. Wybór chemii WAKOL")

    if "pro_products_count" not in st.session_state:
        st.session_state.pro_products_count = 1

    # Lista produktów: pokazujemy nazwy handlowe, bez technicznych duplikatów (np. 3× MS 230, 2× bariera PU 280)
    product_keys = ["BRAK"]
    _seen_names = set()
    for _k, _v in PRODUCTS.items():
        if _v['name'] not in _seen_names:
            _seen_names.add(_v['name'])
            product_keys.append(_k)
    _pro_name = lambda k: "— brak —" if k == "BRAK" else PRODUCTS[k]['name']
    pro_selected_products = []

    for i in range(st.session_state.pro_products_count):
        st.markdown(f"**Produkt nr {i+1}**")
        col1, col2, col3 = st.columns([2, 1, 1])
        with col1:
            prod_key = st.selectbox(f"Wybierz produkt {i+1}", product_keys, format_func=_pro_name, key=f"pro_prod_{i}")
        if prod_key == "BRAK":
            continue

        prod = PRODUCTS[prod_key]
        area_factor = pro_area if pro_area is not None else 0.0
        unit = prod.get('unit', 'kg')
        with col2:
            if 'usage_per_mm' in prod:
                # Masy samorozlewne: zużycie liczone od grubości warstwy
                thick = st.number_input("Grubość warstwy (mm)", min_value=0.0, value=5.0, step=1.0, key=f"pro_thick_{i}")
                total_qty = area_factor * thick * prod['usage_per_mm']
            elif unit == "kpl.":
                total_qty = st.number_input("Liczba kompletów", min_value=0.0, value=1.0, step=1.0, key=f"pro_qty_{i}")
            elif unit == "kg":
                default_usage_g = prod.get('usage', 0.0)
                if default_usage_g < 10.0:
                    default_usage_g = default_usage_g * 1000.0
                usage_input = st.number_input("Zużycie (g/m²)", min_value=0.0, value=float(default_usage_g), step=10.0, key=f"pro_usage_g_{i}")
                total_qty = (area_factor * usage_input) / 1000.0
            else:
                # Produkty liczone w m² (siatka, maty, płyty RP / poliestrowe)
                usage_input = st.number_input(f"Zużycie ({unit}/m²)", min_value=0.0, value=1.0, step=0.1, key=f"pro_usage_other_{i}")
                total_qty = area_factor * usage_input
        with col3:
            # Zwykły tekst zamiast zablokowanego pola – pole z kluczem nie odświeżało się i pokazywało 0
            st.markdown(f"Łączna ilość<br>**{total_qty:.2f} {unit}**", unsafe_allow_html=True)

        pro_selected_products.append({"key": prod_key, "usage": total_qty})

    if st.button("➕ Dodaj kolejny produkt"):
        st.session_state.pro_products_count += 1
        st.rerun()
        
    st.divider()
    include_cost = st.checkbox("Dołącz wstępny kosztorys materiałowy do protokołu (Netto)", value=True, key="pro_cost")
    
    if st.button("GENERUJ PROTOKÓŁ PRO", type="primary", use_container_width=True):
        if not pro_area:
            st.error("Proszę podać powierzchnię inwestycji (m²)!")
            st.session_state["pro_generated"] = False
        else:
            st.session_state["pro_generated"] = True

    if st.session_state.get("pro_generated", False):
        if not pro_area:
            st.error("Proszę podać powierzchnię inwestycji (m²)!")
            return
        st.divider()
        insert_header()
        rep = ReportBuilder()
        
        # Nagłówek
        tytul = f"Dotyczy: Protokół z robót przygotowawczych w obiekcie:\nAdres: {adres}, {miejscowosc}\nDla: {nazwa_klienta}\n\nSzanowni Państwo,\n\nW dniu {data_badania.strftime('%d.%m.%Y')} zalecono następujący system przygotowania podłoża pod instalację okładziny: {pro_okladzina}.\n\n"
        rep.write(tytul)
        
        if opis_pro.strip():
            rep.write(opis_pro.strip())
            rep.write("\n---\n")

        if czynnosci.strip():
            rep.write("**Sposób przygotowania:**")
            rep.write(f"* {czynnosci.strip()}")

        # Zbieramy materiały do kosztorysu bez wypisywania tekstów produktów
        selected_keys = [p['key'] for p in pro_selected_products if p['usage'] > 0]
        dane_pro = {
            'written_texts': set(selected_keys),  # blokuje wypisywanie opisów produktów
            'materials': [],
            'area_m2': pro_area,
            'include_cost': include_cost,
        }

        for p in pro_selected_products:
            key = p['key']
            needed = p['usage']
            if needed > 0:
                write_and_track(dane_pro, rep, key, custom_kg=needed)
            else:
                st.warning(f"Produkt {PRODUCTS[key]['name']} ma ustawione zużycie 0. Zostanie pominięty w kosztorysie.")
                
        rep.write("\n---\n")
        render_potrzebne_materialy(dane_pro, rep)
        
        rep.write("\n**Prosimy o zapoznanie się z kartami technicznymi zalecanych produktów WAKOL.**\n\nPodstawą naszego zalecenia jest stosowanie i prawidłowa obróbka wszystkich wymienionych materiałów firmy WAKOL w podanej kolejności, z zachowaniem zasad sztuki budowlanej, obowiązujących norm i instrukcji.\n\nW przypadku jakichkolwiek pytań lub wątpliwości proszę o kontakt pod numerem telefonu: 603 214 218\n\nZ poważaniem,\n\nLoba-Wakol Polska Sp. z o.o.\n" + autor)
        
        st.markdown(podlinkuj_produkty_wakol(rep.get_markdown()))

        st.divider()
        if EXPORTS_READY:
            safe_adres = adres.replace(' ', '_').replace('/', '_').replace('.', '')
            safe_miejscowosc = miejscowosc.replace(' ', '_').replace('/', '_').replace('.', '')
            safe_klient = nazwa_klienta.replace(' ', '_').replace('/', '_')
            base_filename = f"{safe_adres}_{safe_miejscowosc}_Protokol_PRO_Wakol_{safe_klient}_{data_badania.strftime('%d-%m-%Y')}"
            col_d1, col_d2 = st.columns(2)
            with col_d1:
                docx_file = cached_generate_docx(rep.get_markdown(), data_badania.strftime('%d.%m.%Y'), autor, None)
                st.download_button(label="📄 Pobierz jako plik Word (.docx)", data=docx_file, file_name=f"{base_filename}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", use_container_width=True, key="pro_dl_docx")
            with col_d2:
                pdf_file = cached_generate_pdf(rep.get_markdown(), data_badania.strftime('%d.%m.%Y'), autor, None)
                if pdf_file:
                    st.download_button(label="📕 Pobierz jako plik PDF (.pdf)", data=pdf_file, file_name=f"{base_filename}.pdf", mime="application/pdf", use_container_width=True, key="pro_dl_pdf")
        else:
            st.error("⚠️ Brak bibliotek do generowania Word/PDF. Dodaj plik `requirements.txt` w swoim repozytorium na GitHubie z zawartością:\n```\npython-docx\nfpdf2\n```")


def render_szybki_asystent(nazwa_klienta, miejscowosc, adres, autor, data_badania):
    st.markdown("### 🧙‍♂️ Szybki Asystent Generatora Protokołów")
    st.caption("Odpowiedz na 3 pytania podstawowe. Aplikacja sama ustali, czy potrzebuje dodatkowych informacji, i automatycznie wygeneruje pełny protokół.")
    
    st.markdown("---")
    st.subheader("1️⃣ Trzy Pytania Bazowe")
    
    col1, col2 = st.columns(2)
    with col1:
        wiz_flooring = st.selectbox(
            "1. Wybierz rodzaj okładziny / podłogi:",
            ["deska warstwowa", "podłoga laminowana", "lity parkiet", "mozaika drewniana", "deska lita", "wykładzina dywanowa", "pcv w rolce", "lvt cienkie", "lvt grube z twardym rdzeniem"],
            key="wiz_flooring"
        )
        wiz_area = st.number_input("Powierzchnia (m²):", min_value=1.0, value=50.0, step=5.0, key="wiz_area")

    with col2:
        wiz_substrate = st.selectbox(
            "2. Wybierz rodzaj podłoża:",
            ["jastrych cementowy", "jastrych anhydrytowy", "podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "suchy jastrych (knauf, fermacell itp.)", "płytki ceramiczne", "płyta fundamentowa", "masa samorozlewna"],
            key="wiz_substrate"
        )
        wiz_heating = st.radio(
            "Ogrzewanie podłogowe:",
            ["NIE", "TAK - wodne klasyczne", "TAK - bruzdowane", "TAK - elektryczne (powierzchniowe)", "TAK - elektryczne (głębokie)"],
            horizontal=True,
            key="wiz_heating"
        )

    st.markdown("##### 3. Wilgotność i Stan Podłoża")
    col3, col4 = st.columns(2)
    with col3:
        wiz_moisture_val = st.number_input(
            "Wynik pomiaru wilgotności (% CM):",
            min_value=0.0,
            max_value=10.0,
            value=1.8 if "anhydryt" not in wiz_substrate else 0.4,
            step=0.1,
            key="wiz_moisture_val"
        )
    with col4:
        wiz_issues = st.multiselect(
            "Identyfikacja stanu i problemów z podłożem:",
            ["Słabe podłoże / złe wyniki rysika", "Pęknięcia podłoża / klawiszowanie", "Nierówności / ubytki / wymagana masa samopoziomująca", "Pozostałości starego kleju / zanieczyszczenia"],
            default=[],
            key="wiz_issues"
        )

    # Dynamic Deterministic Logic for Follow-up Questions
    st.markdown("---")
    st.subheader("2️⃣ Pytania Doprecyzowujące (Automatyczna Analiza Potrzeb)")
    
    needs_curing_q = (wiz_heating != "NIE") and (wiz_substrate not in ["podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "płytki ceramiczne"])
    
    # Calculate moisture norm limits
    is_heating_on = (wiz_heating != "NIE")
    if wiz_substrate in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
        moisture_limit = 0.3 if is_heating_on else 0.5
    else:
        moisture_limit = 1.5 if is_heating_on else 1.8

    is_over_moisture = wiz_moisture_val > moisture_limit if wiz_substrate not in ["podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "płytki ceramiczne"] else False

    needs_moisture_q = is_over_moisture
    needs_strength_q = "Słabe podłoże / złe wyniki rysika" in wiz_issues
    needs_cracks_q = "Pęknięcia podłoża / klawiszowanie" in wiz_issues
    needs_leveling_q = "Nierówności / ubytki / wymagana masa samopoziomująca" in wiz_issues or wiz_flooring in ["lvt cienkie", "pcv w rolce", "wykładzina dywanowa"]
    needs_glue_q = wiz_flooring in ["deska warstwowa", "lity parkiet", "deska lita", "mozaika drewniana"]

    no_extra_questions = not (needs_curing_q or needs_moisture_q or needs_strength_q or needs_cracks_q or needs_leveling_q or needs_glue_q)
    
    if no_extra_questions:
        st.info("✅ Podstawowe parametry są wystarczające – brak konieczności zadawania dodatkowych pytań!")

    wiz_curing_done = "TAK"
    if needs_curing_q:
        st.markdown("❓ **Wykryto ogrzewanie podłogowe.** Czy przeprowadzono i udokumentowano proces wygrzewania jastrychu?")
        wiz_curing_done = st.radio("Wygrzewanie podłoża:", ["TAK", "NIE"], horizontal=True, key="wiz_curing_done")

    wiz_barrier_choice = "ODCINANIE"
    if needs_moisture_q:
        st.warning(f"⚠️ **Pomiar wilgotności {wiz_moisture_val}% CM przekracza normę ({moisture_limit}% CM).**")
        wiz_barrier_choice = st.radio(
            "Jakie postępowanie w sprawie wilgoci wybierasz?",
            ["ODCINANIE - Aplikacja gruntówki odcinającej wilgoć (WAKOL PU 280 / MS 260)", "CZEKANIE - Wstrzymanie prac do czasu wyschnięcia podłoża"],
            key="wiz_barrier_choice"
        )

    wiz_primer_strength = "PS 275"
    if needs_strength_q:
        st.markdown("❓ **Wykryto słabe podłoże.** Wybierz system wzmocnienia powierzchni:")
        wiz_primer_strength = st.selectbox(
            "Grunt głęboko penetrujący / wzmacniający:",
            ["WAKOL PS 275 (dwukrotne gruntowanie wzmacniające + piasek)", "WAKOL PU 280 (gruntowanie wzmacniające poliuretanowe)", "WAKOL D 3004 (gruntowanie dyspersyjne na słabsze jastrychy)"],
            key="wiz_primer_strength"
        )

    wiz_crack_repair = "TAK"
    if needs_cracks_q:
        st.markdown("❓ **Wykryto pęknięcia / klawiszowanie.** Czy wykonujemy klamrowanie żywicą?")
        wiz_crack_repair = st.radio("Klamrowanie pęknięcia:", ["TAK - WAKOL PS 230 + klamry stalowe", "NIE"], horizontal=True, key="wiz_crack_repair")

    wiz_leveling_choice = "Z 615"
    if needs_leveling_q:
        st.markdown("❓ **Potrzeba wyrównania podłoża.** Wybierz masę samopoziomującą:")
        wiz_leveling_choice = st.selectbox(
            "Masa samopoziomująca / naprawcza:",
            ["WAKOL Z 615 (standardowa masa samopoziomująca 1-10mm)", "WAKOL Z 675 (masa samopoziomująca odporna na wysokie obciążenia)", "WAKOL Z 645 (szybka masa naprawcza do ubytków)"],
            key="wiz_leveling_choice"
        )

    wiz_glue_type = "MS 260"
    if needs_glue_q:
        st.markdown("❓ **Wybór kleju do parkietu / deski.** Wybierz klej WAKOL:")
        wiz_glue_type = st.selectbox(
            "Rodzaj kleju do podłogi drewnianej:",
            ["WAKOL MS 260 (twardo-elastyczny silanowy - zalecany)", "WAKOL MS 230 (elastyczny silanowy)", "WAKOL PU 225 (dwuskładnikowy poliuretanowy)"],
            key="wiz_glue_type"
        )

    st.markdown("---")
    if st.button("⚡ GENERUJ PROTOKÓŁ Z ASYSTENTA", type="primary", use_container_width=True):
        st.session_state["wiz_generated"] = True

    if st.session_state.get("wiz_generated", False):
        st.divider()
        insert_header()
        rep = ReportBuilder()

        # Construct data dict for report generators
        dane_wiz = {
            'area_name': 'Inwestycja (Szybki Asystent)',
            'substrate': wiz_substrate,
            'area_m2': wiz_area,
            'firma': 'Wakol',
            'written_texts': set(),
            'materials': [],
            'images': {},
            'heating_exists': "NIE" if wiz_heating == "NIE" else "TAK",
            'h_type': wiz_heating.replace("TAK - ", ""),
            'heating_curing_done': wiz_curing_done if wiz_heating != "NIE" else "NIE DOTYCZY",
            'curing_not_done': (wiz_curing_done == "NIE" and wiz_heating != "NIE"),
            'moisture': "ponadnormatywnie wilgotne" if is_over_moisture else "normatywnie suche",
            'moisture_val': wiz_moisture_val,
            'moisture_decision': "odcinamy wilgoć" if (is_over_moisture and "ODCINANIE" in wiz_barrier_choice) else "nie odcinamy",
            'needs_levelling': "TAK" if (needs_leveling_q and "Brak" not in wiz_leveling_choice) else "NIE",
            'crack_repair': "TAK" if ("TAK" in wiz_crack_repair) else "NIE",
            'strength_val': 2 if needs_strength_q else 4,
            'strength_text': "słabe podłoże (badanie rysikiem)" if needs_strength_q else "podłoże zwarte i mocne",
            'klej_typ': "twardo-elastyczny" if "MS 260" in wiz_glue_type else ("elastyczny" if "MS 230" in wiz_glue_type else "sztywny"),
            'already_levelled': "NIE",
            'include_cost': True
        }

        tytul = f"Dotyczy: Ekspertyza techniczna i protokół wykonany przez Asystenta WAKOL:\nAdres: {adres}, {miejscowosc}\nDla: {nazwa_klienta}\n\nW dniu {data_badania.strftime('%d.%m.%Y')} przeprowadzono wstępną analizę techniczną podłoża pod montaż okładziny: **{wiz_flooring}** na powierzchni **{wiz_area} m²**.\n\n"
        rep.write(tytul)

        if wiz_flooring in ["deska warstwowa", "podłoga laminowana", "lity parkiet", "mozaika drewniana"]:
            generate_report_deska_warstwowa(dane_wiz, rep)
        elif wiz_flooring == "deska lita":
            generate_report_deska_lita(dane_wiz, rep)
        elif wiz_flooring == "lvt cienkie":
            generate_report_lvt_cienkie(dane_wiz, rep)
        elif wiz_flooring == "pcv w rolce":
            generate_report_pcv_w_rolce(dane_wiz, rep)
        elif wiz_flooring == "wykładzina dywanowa":
            generate_report_wykladzina_dywanowa(dane_wiz, rep)
        elif wiz_flooring == "lvt grube z twardym rdzeniem":
            generate_report_lvt_grube(dane_wiz, rep)

        st.markdown(podlinkuj_produkty_wakol(rep.get_markdown()))
        
        # --- KONFIGURATOR ZAMÓWIENIA MATERIAŁÓW DLA WERSJI PRO ---
        st.divider()
        st.markdown("<h2 style='color: #005293;'>🛒 Formularz Zamówienia Materiałów (Wersja PRO)</h2>", unsafe_allow_html=True)
        st.info("💡 **Na podstawie wybranych materiałów w Wersji PRO** możesz poniżej skonfigurować gotowe zamówienie klienta, podać adres wysyłki (np. adres biura lub budowy) oraz wygenerować i wysłać zamówienie.")

        pro_materials = dane_pro.get('materials', [])
        if pro_materials and include_cost:
            with st.expander("📦 Specyfikacja zamawianych produktów (Wersja PRO - pełne opakowania)", expanded=True):
                order_items = []
                total_order_netto = 0.0
                
                for idx, m in enumerate(pro_materials):
                    if m.get('price_per_unit', 0) > 0:
                        name = m['name']
                        combo = m.get('combo', f"{m['bought_qty']} {m.get('unit', 'kg')}")
                        price = m.get('price_per_unit', 0.0)
                        bought_qty = m.get('bought_qty', 0)
                        cost = bought_qty * price
                        
                        c1, c2, c3, c4 = st.columns([3, 2, 2, 2])
                        with c1:
                            st.markdown(f"**{name}**")
                        with c2:
                            st.markdown(f"Opakowania: `{combo}`")
                        with c3:
                            st.markdown(f"Cena jedn.: `{price:.2f} PLN`")
                        with c4:
                            st.markdown(f"**{cost:.2f} PLN netto**")
                        
                        total_order_netto += cost
                        order_items.append({
                            'name': name,
                            'combo': combo,
                            'cost': cost
                        })
                
                total_order_brutto = total_order_netto * 1.23
                st.markdown("---")
                st.markdown(f"#### **Łączna wartość zamówienia:** `<span style='color:#005293;'>{total_order_netto:.2f} PLN netto</span>` ({total_order_brutto:.2f} PLN brutto z VAT 23%)", unsafe_allow_html=True)

            st.markdown("#### 🚚 Dane zamawiającego i Adres Dostawy / Wysyłki")
            col_o1, col_o2 = st.columns(2)
            with col_o1:
                ord_client = st.text_input("Zamawiający (Klient / Firma):", value=nazwa_klienta if nazwa_klienta else "Klient", key="pro_ord_client_field")
                ord_contact = st.text_input("Osoba do kontaktu / Telefon:", value=f"{autor} (tel. 603 214 218)", key="pro_ord_contact_field")
                ord_email = st.text_input("E-mail zamawiającego / do odpowiedzi:", value="biuro@loba-wakol.pl", key="pro_ord_email_field")
            with col_o2:
                ord_address = st.text_input("Adres dostawy / wysyłki (np. adres biura / budowy):", value=f"{adres}, {miejscowosc}".strip(', '), key="pro_ord_address_field")
                ord_delivery_method = st.selectbox("Sposób wysyłki / dostawy:", [
                    "📦 Wysyłka pocztowa / kurierska na adres biura",
                    "🚚 Dostawa z rozładunkiem na plac budowy",
                    "🏢 Odbiór osobisty z magazynu Loba-Wakol"
                ], key="pro_ord_delivery_method_field")
                ord_notes = st.text_input("Uwagi do zamówienia:", value="Prosimy o potwierdzenie terminu realizacji zamówienia.", key="pro_ord_notes_field")

            # Generowanie tekstu zamówienia
            order_doc_str = f"""==================================================
ZAMÓWIENIE MATERIAŁÓW LOBA-WAKOL (WERSJA PRO)
==================================================
Data zamówienia: {data_badania.strftime('%d.%m.%Y')}
Zamawiający: {ord_client}
Kontakt: {ord_contact}
E-mail: {ord_email}

ADRES DOSTAWY / WYSYŁKI:
{ord_address}
Sposób dostawy: {ord_delivery_method}
Uwagi do zamówienia: {ord_notes}

ZAMAWIANE MATERIAŁY (PEŁNE OPAKOWANIA):
"""
            for idx, item in enumerate(order_items):
                order_doc_str += f"{idx+1}. {item['name']} -> {item['combo']} | Wartość netto: {item['cost']:.2f} PLN\n"

            order_doc_str += f"""--------------------------------------------------
ŁĄCZNA WARTOŚĆ ZAMÓWIENIA NETTO:  {total_order_netto:.2f} PLN
ŁĄCZNA WARTOŚĆ ZAMÓWIENIA BRUTTO (23% VAT): {total_order_brutto:.2f} PLN
==================================================
"""

            st.markdown("#### 📄 Treść zamówienia (gotowa do wysyłki)")
            st.text_area("Formularz Zamówienia (tekst do skopiowania):", value=order_doc_str, height=220, key="pro_ord_text_area_field")

            import urllib.parse
            mail_subj = urllib.parse.quote(f"ZAMÓWIENIE MATERIAŁÓW (PRO) - {ord_client} - {ord_address}")
            mail_body = urllib.parse.quote(order_doc_str)
            mailto_url = f"mailto:{ord_email}?subject={mail_subj}&body={mail_body}"

            c_b1, c_b2 = st.columns(2)
            with c_b1:
                st.markdown(f'<a href="{mailto_url}" target="_blank" style="display: block; text-align: center; background-color: #005293; color: white; padding: 12px 20px; text-decoration: none; border-radius: 6px; font-weight: bold; font-size: 15px;">✉️ Wyślij zamówienie e-mailem</a>', unsafe_allow_html=True)
            with c_b2:
                st.download_button(
                    label="📄 Pobierz Druk Zamówienia (.txt)",
                    data=order_doc_str,
                    file_name=f"Zamowienie_PRO_{ord_client.replace(' ', '_')}_{data_badania.strftime('%Y%m%d')}.txt",
                    mime="text/plain",
                    use_container_width=True,
                    key="pro_dl_order_txt"
                )

        st.divider()

        if EXPORTS_READY:
            col_d1, col_d2 = st.columns(2)
            safe_adres = adres.replace(' ', '_').replace('/', '_').replace('.', '')
            safe_miejscowosc = miejscowosc.replace(' ', '_').replace('/', '_').replace('.', '')
            data_str = data_badania.strftime('%d-%m-%Y')
            safe_klient = nazwa_klienta.replace(' ', '_').replace('/', '_')
            base_filename = f"{safe_adres}_{safe_miejscowosc}_Protokol_PRO_Wakol_{safe_klient}_{data_str}"
            
            with col_d1:
                docx_file = cached_generate_docx(rep.get_markdown(), data_badania.strftime('%d.%m.%Y'), autor, None)
                st.download_button(label="📄 Pobierz jako plik Word (.docx)", data=docx_file, file_name=f"{base_filename}.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", use_container_width=True)
            with col_d2:
                pdf_file = cached_generate_pdf(rep.get_markdown(), data_badania.strftime('%d.%m.%Y'), autor, None)
                if pdf_file:
                    st.download_button(label="📕 Pobierz jako plik PDF (.pdf)", data=pdf_file, file_name=f"{base_filename}.pdf", mime="application/pdf", use_container_width=True)


def parse_spoken_text(text: str):
    import re
    text = text.lower()
    
    num_words = {
        "zero": 0,
        "jeden": 1, "jedna": 1, "jedno": 1, "jednego": 1, "jednej": 1, "jednym": 1, "jedną": 1,
        "dwa": 2, "dwie": 2, "dwóch": 2, "dwu": 2, "dwom": 2, "dwiema": 2,
        "trzy": 3, "trzech": 3, "trzem": 3, "trzema": 3,
        "cztery": 4, "czterech": 4, "czterem": 4, "czterema": 4,
        "pięć": 5, "pięciu": 5, "pięcioma": 5,
        "sześć": 6, "sześciu": 6, "sześcioma": 6,
        "siedem": 7, "siedmiu": 7, "siedmioma": 7,
        "osiem": 8, "ośmiu": 8, "ośmioma": 8,
        "dziewięć": 9, "dziewięciu": 9, "dziewięcioma": 9,
        "dziesięć": 10, "dziesięciu": 10,
        "jedenaście": 11, "jedenaścioro": 11,
        "dwanaście": 12, "dwanaścioro": 12,
        "trzynaście": 13, "czternaście": 14, "piętnaście": 15, "szesnaście": 16,
        "siedemnaście": 17, "osiemnaście": 18, "dziewiętnaście": 19,
        "dwadzieścia": 20, "dwudziestu": 20,
        "trzydzieści": 30, "trzydziestu": 30,
        "czterdzieści": 40, "czterdziestu": 40,
        "pięćdziesiąt": 50, "pięćdziesięciu": 50,
        "sześćdziesiąt": 60, "sześćdziesięciu": 60,
        "siedemdziesiąt": 70, "siedemdziesięciu": 70,
        "osiemdziesiąt": 80, "osiemdziesięciu": 80,
        "dziewięćdziesiąt": 90, "dziewięćdziesięciu": 90,
        "sto": 100, "stu": 100, "półtora": 1.5
    }
    
    def text_to_num(val_str):
        val_str = val_str.replace(",", ".").replace("–", "-").strip()
        if re.match(r"^\d+(\.\d+)?$", val_str):
            return float(val_str)
            
        # Preprocess "i" as decimal separator if it connects numbers
        words_temp = val_str.split()
        for idx in range(1, len(words_temp) - 1):
            if words_temp[idx].lower() == "i":
                prev_w = re.sub(r'[^\w]', '', words_temp[idx-1].lower())
                next_w = re.sub(r'[^\w]', '', words_temp[idx+1].lower())
                
                numeric_words = ["zero", "jeden", "dwa", "trzy", "cztery", "pięć", "piec", "sześć", "szesc", "siedem", "osiem", "dziewięć", "dziewiec"]
                prev_is_num = prev_w.isdigit() or prev_w in numeric_words or prev_w in num_words
                next_is_num = next_w.isdigit() or next_w in numeric_words or next_w in ["pół", "pol"] or next_w in num_words
                
                if prev_is_num and next_is_num:
                    words_temp[idx] = "przecinek"
        val_str = " ".join(words_temp)
        
        words = val_str.split()
        total = 0.0
        temp = 0.0
        has_comma = False
        comma_val = 0.0
        comma_divisor = 10.0
        
        for w in words:
            w_clean = re.sub(r'[^\w,.]', '', w.lower())
            if not w_clean:
                continue
            # Strip trailing dot/comma from non-digit words
            if not any(c.isdigit() for c in w_clean):
                w_clean = w_clean.strip('.').strip(',')
                
            if w_clean in ["przecinek", "kropka", "i", "point", "o", "koma", ",", "."]:
                if w_clean in ["przecinek", "kropka", "koma", ",", "."]:
                    has_comma = True
                continue
            if w_clean == "pół" or w_clean == "pol":
                if has_comma:
                    comma_val += 0.5
                else:
                    total += 0.5
                continue
            
            if w_clean in num_words:
                val = num_words[w_clean]
                if has_comma:
                    comma_val += val / comma_divisor
                    comma_divisor *= 10.0
                else:
                    if val >= 100:
                        total += val
                    elif val >= 10:
                        temp = val
                    else:
                        total += temp + val
                        temp = 0
            else:
                match = re.search(r"\d+(\.\d+)?", w_clean)
                if match:
                    val = float(match.group(0))
                    if has_comma:
                        comma_val += val / comma_divisor
                        comma_divisor *= 10.0
                    else:
                        total += val
        if temp > 0:
            total += temp
        return total + comma_val

    parsed = {}
    structured = False
    lines = text.split('\n')
    for line in lines:
        if ':' in line or '=' in line:
            parts = re.split(r'[:=]', line, 1)
            if len(parts) == 2:
                key = parts[0].strip().lower()
                if any(k in key for k in ["podłoż", "podloz", "jastrych", "substrate", "wilgo", "moisture", "metra", "powierzchni", "area", "m2", "wytrzymał", "wytrzymal", "strength", "moc"]):
                    structured = True
                    break

    sub_mappings = {
        "jastrych cementowy": ["cementowy", "cementowa", "cement"],
        "jastrych anhydrytowy": ["anhydrytowy", "anhydrytowa", "anhydryt"],
        "suchy jastrych (knauf, fermacell itp.)": ["suchy", "knauf", "fermacell"],
        "płyta fundamentowa": ["fundamentowa", "fundament"],
        "podłoże drewniane (parkiet, deska)": ["drewniane", "drewno", "parkiet", "deska", "deski"],
        "podłoże z płyty OSB": ["osb", "oesbe"],
        "płytki ceramiczne": ["ceramiczne", "płytki", "kafelki", "terakota", "gres"],
        "masa samorozlewna": ["samorozlewna", "samopoziomująca", "samopoziomujaca"],
        "strefy mokre": ["mokre", "mokra", "łazienka", "łazienki"]
    }

    # 1. Substrate
    if "substrate" not in parsed:
        if any(k in text for k in ["jastrych", "podłoże", "podloze"]) and not any(k in text for k in ["cementow", "anhydrytow", "suchy", "drewnian", "osb", "ceramiczn", "samorozlewn"]):
            parsed["substrate"] = "jastrych cementowy"
        else:
            for sub_name, keywords in sub_mappings.items():
                if any(kw in text for kw in keywords):
                    if sub_name == "podłoże drewniane (parkiet, deska)" and "okładzin" in text:
                        continue
                    parsed["substrate"] = sub_name
                    break

    flooring_mappings = {
        "deska warstwowa": ["warstwowa", "deski warstwowe"],
        "podłoga laminowana": ["laminowana", "laminat", "panele laminowane", "laminowane"],
        "lity parkiet": ["lity", "parkiet lity"],
        "mozaika drewniana": ["mozaika"],
        "deska lita": ["lita", "deski lite"],
        "wykładzina dywanowa": ["dywanowa", "dywan"],
        "pcv w rolce": ["pcv", "pecefa"],
        "lvt cienkie": ["lvt cienkie", "cienki winyl", "cienkie panele", "cienkie lvt", "lvt cienki"],
        "lvt grube z twardym rdzeniem": ["lvt grube", "gruby winyl", "twardy rdzeń", "twardym rdzeniem", "spc"]
    }
    for fl_name, keywords in flooring_mappings.items():
        if any(kw in text for kw in keywords):
            parsed["flooring_type"] = fl_name
            break
            
    # 3. Moisture (wilgotność)
    tokens = text.split()
    moisture_keywords = ["wilgotność", "wilgotnosci", "wilgoć", "wilgoc", "procent", "cm"]
    for i, token in enumerate(tokens):
        if any(kw in token for kw in moisture_keywords):
            before_tokens = tokens[max(0, i-3):i]
            after_tokens = tokens[i+1:min(len(tokens), i+4)]
            
            val_after = text_to_num(" ".join(after_tokens))
            if 0 < val_after < 15.0:
                parsed["moisture"] = val_after
                break
            val_before = text_to_num(" ".join(before_tokens))
            if 0 < val_before < 15.0:
                parsed["moisture"] = val_before
                break

    # 4. Area (metraż / powierzchnia)
    area_keywords = ["metr", "m2", "kwadrat", "powierzchni", "metraż", "obszar"]
    for i, token in enumerate(tokens):
        if any(kw in token for kw in area_keywords):
            before_tokens = tokens[max(0, i-3):i]
            after_tokens = tokens[i+1:min(len(tokens), i+4)]
            
            val_before = text_to_num(" ".join(before_tokens))
            if val_before > 0 and val_before != parsed.get("moisture"):
                parsed["area_m2"] = val_before
                break
            val_after = text_to_num(" ".join(after_tokens))
            if val_after > 0 and val_after != parsed.get("moisture"):
                parsed["area_m2"] = val_after
                break
            
    # 5. Heating (ogrzewanie / wyżymanie)
    if any(kw in text for kw in ["ogrzewanie", "podłogówka", "podłogowe", "grzewcza", "wyżymanie", "wyżymania"]):
        parsed["heating_exists"] = "TAK"
        if "bruzdowane" in text:
            parsed["h_type"] = "bruzdowane"
        elif "elektryczne" in text or "elektryczna" in text:
            parsed["h_type"] = "elektryczne (powierzchniowe)"
        elif "wodne" in text or "klasyczne" in text:
            parsed["h_type"] = "wodne klasyczne"
            
        # Parse curing done (wygrzewanie / wyżymanie)
        if any(kw in text for kw in ["nie wygrz", "niewygrz", "brak wygrz", "nie przeprowadz", "nieprzeprowadz", "bez wygrz", "niewyżym", "nie wyżym", "brak wyżym", "wyżymanie nie", "wyżymania nie"]):
            parsed["heating_curing_done"] = "NIE"
        elif any(kw in text for kw in ["wygrzany", "wygrzanie", "przeprowadzony", "wyżymane", "wyżymanie", "przeprowadzono wyżymanie"]):
            parsed["heating_curing_done"] = "TAK"
    elif any(kw in text for kw in ["brak ogrzewania", "nie ma ogrzewania", "bez ogrzewania", "bez wyżymania", "brak wyżymania"]):
        parsed["heating_exists"] = "NIE"
        
    # 6. Strength (wytrzymałość)
    if "bardzo słab" in text or "bardzo slab" in text:
        parsed["strength_val"] = 1
    elif "słab" in text or "slab" in text:
        if "umiarkowanie" in text:
            parsed["strength_val"] = 3
        else:
            parsed["strength_val"] = 2
    elif "umiarkowanie mocn" in text:
        parsed["strength_val"] = 4
    elif "mocn" in text:
        if "umiarkowanie" in text:
            parsed["strength_val"] = 4
        else:
            parsed["strength_val"] = 5
            
    # 7. Additional Info (czynności dodatkowe / informacje dodatkowe)
    for kw in ["czynności dodatkowe", "czynnosci dodatkowe", "dodatkowe informacje", "dodatkowo"]:
        if kw in text:
            idx = text.find(kw)
            extracted = text[idx + len(kw):].strip()
            extracted = re.sub(r'^[:=\-\s]+', '', extracted)
            extracted = re.sub(r'^(to|są|jest)\s+', '', extracted, flags=re.IGNORECASE)
            if extracted:
                parsed["dodatkowe_informacje"] = extracted
                break
                
    # 8. Preparatory Activities (czynności przygotowawcze)
    for kw in ["czynności przygotowawcze", "czynnosci przygotowawcze", "przygotowanie podłoża", "przygotowanie podloza"]:
        if kw in text:
            idx = text.find(kw)
            extracted = text[idx + len(kw):].strip()
            extracted = re.sub(r'^[:=\-\s]+', '', extracted)
            extracted = re.sub(r'^(to|są|jest)\s+', '', extracted, flags=re.IGNORECASE)
            if extracted:
                parsed["dodatkowe_czynnosci"] = extracted
                break

    # Resolve overlaps
    if "dodatkowe_informacje" in parsed and "dodatkowe_czynnosci" in parsed:
        info = parsed["dodatkowe_informacje"]
        for kw in ["czynności przygotowawcze", "czynnosci przygotowawcze", "przygotowanie podłoża", "przygotowanie podloza"]:
            if kw in info.lower():
                cut_idx = info.lower().find(kw)
                parsed["dodatkowe_informacje"] = info[:cut_idx].strip().rstrip('.').rstrip(',')
                break

    return parsed

def generate_voice_feedback(parsed, active_id):
    feedback = []
    
    # 1. Confirm what was understood in this turn
    updates = []
    if "substrate" in parsed:
        updates.append(f"podłoże: {parsed['substrate']}")
    if "area_m2" in parsed:
        updates.append(f"powierzchnia: {parsed['area_m2']} metrów kwadratowych")
    if "moisture" in parsed:
        updates.append(f"wilgotność: {parsed['moisture']} procent")
    if "heating_exists" in parsed:
        status = "z ogrzewaniem podłogowym" if parsed["heating_exists"] == "TAK" else "bez ogrzewania podłogowego"
        updates.append(status)
        if "heating_curing_done" in parsed:
            curing_status = "wygrzewanie przeprowadzone" if parsed["heating_curing_done"] == "TAK" else "wygrzewanie nieprzeprowadzone"
            updates.append(curing_status)
    if "strength_val" in parsed:
        labels = {1: "bardzo słabe", 2: "słabe", 3: "umiarkowanie słabe", 4: "umiarkowanie mocne", 5: "mocne"}
        updates.append(f"wytrzymałość: {labels.get(parsed['strength_val'])}")
    if "dodatkowe_informacje" in parsed:
        updates.append(f"dodatkowe informacje: {parsed['dodatkowe_informacje']}")
    if "dodatkowe_czynnosci" in parsed:
        updates.append(f"dodatkowe czynności: {parsed['dodatkowe_czynnosci']}")
        
    if updates:
        feedback.append("Zrozumiałem: " + ", ".join(updates) + ".")
    else:
        feedback.append("Słucham Cię.")

    # 2. Check for missing values for active area
    substrate = st.session_state.get(f"input_substrate_{active_id}")
    area = st.session_state.get(f"input_area_m2_{active_id}")
    heating = st.session_state.get(f"input_heating_exists_{active_id}")
    
    # Check moisture depending on substrate/heating
    needs_moisture = True
    if substrate in ["podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "płytki ceramiczne", "suchy jastrych (knauf, fermacell itp.)"]:
        needs_moisture = False
        
    moisture = None
    if needs_moisture:
        if heating == "TAK":
            moisture = st.session_state.get(f"jastrych_moisture_val_{active_id}")
        else:
            moisture = st.session_state.get(f"moisture_val_{active_id}")
            
    strength = st.session_state.get(f"strength_val_slider_{active_id}")

    # Prompt questions chronologically
    if not substrate:
        feedback.append("Jaki jest rodzaj podłoża?")
    elif needs_moisture and moisture is None:
        feedback.append("Jaki jest poziom wilgoci podłoża?")
    elif area is None:
        feedback.append("Podaj powierzchnię inwestycji.")
    elif heating is None:
        feedback.append("Czy na podłożu jest zainstalowane ogrzewanie podłogowe?")
    elif strength is None and substrate not in ["podłoże z płyty OSB", "suchy jastrych (knauf, fermacell itp.)", "podłoże drewniane (parkiet, deska)"]:
        feedback.append("Jaka jest wytrzymałość podłoża?")
    else:
        feedback.append("Wprowadzono wszystkie dane. Formularz jest kompletny.")
        
    return " ".join(feedback)

def apply_parsed_values(parsed, active_id, active_sub_idx):
    if "substrate" in parsed:
        st.session_state[f"input_substrate_{active_id}"] = parsed["substrate"]
        if "substrates" in st.session_state and active_sub_idx < len(st.session_state.substrates):
            st.session_state.substrates[active_sub_idx]["substrate_type"] = parsed["substrate"]
    if "flooring_type" in parsed:
        st.session_state["input_flooring_type"] = parsed["flooring_type"]
    if "area_m2" in parsed:
        st.session_state[f"input_area_m2_{active_id}"] = float(parsed["area_m2"])
    if "heating_exists" in parsed:
        st.session_state[f"input_heating_exists_{active_id}"] = parsed["heating_exists"]
        if "h_type" in parsed:
            st.session_state[f"input_h_type_{active_id}"] = parsed["h_type"]
        if "heating_curing_done" in parsed:
            st.session_state[f"input_heating_curing_done_{active_id}"] = parsed["heating_curing_done"]
    if "strength_val" in parsed:
        st.session_state[f"strength_val_slider_{active_id}"] = int(parsed["strength_val"])
    if "dodatkowe_informacje" in parsed:
        st.session_state[f"input_dodatkowe_informacje_{active_id}"] = parsed["dodatkowe_informacje"]
    if "dodatkowe_czynnosci" in parsed:
        st.session_state[f"input_dodatkowe_czynnosci_{active_id}"] = parsed["dodatkowe_czynnosci"]
    if "moisture" in parsed:
        moisture = parsed["moisture"]
        sub = st.session_state.get(f"input_substrate_{active_id}", parsed.get("substrate"))
        heating = st.session_state.get(f"input_heating_exists_{active_id}", parsed.get("heating_exists", "NIE"))
        already_levelled = st.session_state.get(f"already_lev_radio_{active_id}", "NIE")
        flooring = st.session_state.get("input_flooring_type", parsed.get("flooring_type"))
        if flooring == "lvt cienkie":
            already_levelled = st.session_state.get(f"lvt_already_lev_{active_id}", "NIE")
        
        if sub == "masa samorozlewna":
            st.session_state[f"masa_moisture_radio_{active_id}"] = "sucha" if moisture <= 2.0 else "mokra"
        elif already_levelled == "TAK":
            st.session_state[f"already_lev_moisture_{active_id}"] = "suche" if moisture <= 2.0 else "ponadnormatywnie wilgotne"
        elif heating == "TAK" and sub != "masa samorozlewna":
            st.session_state[f"jastrych_moisture_val_{active_id}"] = float(moisture)
        else:
            st.session_state[f"moisture_val_{active_id}"] = float(moisture)

def render_voice_assistant(active_id):
    import json
    st.markdown("### 🎙️ Sterowanie Głosowe (Asystent)")
    
    if "voice_success_msg" in st.session_state:
        msg_data = st.session_state["voice_success_msg"]
        del st.session_state["voice_success_msg"]
        
        st.success(f"🎙️ **Przetworzono:** \"{msg_data['text']}\"")
        details = []
        parsed = msg_data["parsed"]
        if "substrate" in parsed: details.append(f"- Rodzaj podłoża: **{parsed['substrate']}**")
        if "flooring_type" in parsed: details.append(f"- Rodzaj okładziny: **{parsed['flooring_type']}**")
        if "area_m2" in parsed: details.append(f"- Powierzchnia: **{parsed['area_m2']} m²**")
        if "moisture" in parsed: details.append(f"- Wilgotność: **{parsed['moisture']} %**")
        if "heating_exists" in parsed: details.append(f"- Ogrzewanie podłogowe: **{parsed['heating_exists']}**")
        if "h_type" in parsed: details.append(f"- Typ ogrzewania: **{parsed['h_type']}**")
        if "heating_curing_done" in parsed: details.append(f"- Proces wygrzewania: **{parsed['heating_curing_done']}**")
        if "strength_val" in parsed: 
            labels = {1: "bardzo słaby", 2: "słaby", 3: "umiarkowanie słaby", 4: "umiarkowanie mocny", 5: "mocny"}
            details.append(f"- Wytrzymałość podłoża: **{labels.get(parsed['strength_val'])}**")
        if "dodatkowe_informacje" in parsed:
            details.append(f"- Dodatkowe informacje: **{parsed['dodatkowe_informacje']}**")
        if "dodatkowe_czynnosci" in parsed:
            details.append(f"- Dodatkowe czynności: **{parsed['dodatkowe_czynnosci']}**")
            
        if details:
            st.markdown("##### Zaktualizowano pola:")
            st.markdown("\n".join(details))
        else:
            st.warning("Nie wykryłem żadnych znanych parametrów w wypowiedzi. Spróbuj użyć konsoli, aby wpisać/edytować wartości.")

    # Fetch and clear tts_msg
    tts_msg = st.session_state.get("tts_msg", "")
    if tts_msg:
        st.session_state["tts_msg"] = ""  # clear it so it only speaks once on load

    # Convert the current state value to JS-safe string
    initial_text = json.dumps(st.session_state.get("voice_text_manual_input", ""))
    js_tts_msg = json.dumps(tts_msg)

    html_code = f"""
    <style>
        #console-textarea:focus {{
            border-color: #FF4B4B;
        }}
        #mic-btn:hover {{
            transform: scale(1.05);
        }}
        #sound-btn:hover {{
            transform: scale(1.05);
        }}
        #clear-btn:hover {{
            background: #eee;
        }}
        #apply-btn:hover {{
            background: #1B5E20;
        }}
    </style>
    
    <div style="font-family: 'Outfit', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; padding: 12px; background: #ffffff; border-radius: 12px; border: 1px solid rgba(0, 0, 0, 0.08); box-shadow: 0 4px 12px rgba(0, 0, 0, 0.05);">
        <!-- Top control bar -->
        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; flex-wrap: wrap; gap: 8px;">
            <div style="display: flex; align-items: center;">
                <button id="mic-btn" style="width: 42px; height: 42px; border-radius: 50%; border: none; background: #FF4B4B; color: white; font-size: 18px; cursor: pointer; display: flex; align-items: center; justify-content: center; transition: all 0.3s ease; box-shadow: 0 2px 8px rgba(255, 75, 75, 0.3); outline: none;">
                    🎙️
                </button>
                <button id="sound-btn" style="width: 34px; height: 34px; margin-left: 8px; border-radius: 50%; border: 1px solid #ccc; background: white; font-size: 14px; cursor: pointer; display: flex; align-items: center; justify-content: center; transition: all 0.2s; outline: none;">
                    🔊
                </button>
                <div id="status-txt" style="margin-left: 12px; color: #555; font-size: 13px; font-weight: 500;">
                    Kliknij mikrofon, aby rozpocząć dyktowanie (tryb ciągły)...
                </div>
            </div>
            <div style="display: flex; gap: 8px;">
                <button id="clear-btn" style="padding: 6px 12px; border-radius: 6px; border: 1px solid #ccc; background: #f9f9f9; color: #333; font-size: 12px; font-weight: 600; cursor: pointer; transition: all 0.2s; outline: none;">
                    Wyczyść
                </button>
                <button id="apply-btn" style="padding: 6px 16px; border-radius: 6px; border: none; background: #2E7D32; color: white; font-size: 12px; font-weight: 600; cursor: pointer; transition: all 0.2s; box-shadow: 0 2px 6px rgba(46, 125, 50, 0.3); outline: none;">
                    Zastosuj do formularza
                </button>
            </div>
        </div>
        
        <!-- Text area for transcript / editing -->
        <textarea id="console-textarea" style="width: 100%; height: 110px; border-radius: 8px; border: 1px solid rgba(0, 0, 0, 0.15); padding: 10px; font-size: 14px; font-family: inherit; line-height: 1.5; resize: none; outline: none; box-sizing: border-box; transition: border-color 0.2s;" placeholder="Zacznij mówić lub wpisz tutaj parametry ręcznie..."></textarea>
    </div>

    <script>
    const micBtn = document.getElementById('mic-btn');
    const soundBtn = document.getElementById('sound-btn');
    const statusTxt = document.getElementById('status-txt');
    const textarea = document.getElementById('console-textarea');
    const clearBtn = document.getElementById('clear-btn');
    const applyBtn = document.getElementById('apply-btn');

    // Prepopulate from Streamlit session state
    textarea.value = {initial_text};

    // Voice Feedback (Mute toggle persistent in localStorage)
    let isMuted = localStorage.getItem('assistant_muted') === 'true';
    updateSoundButton();

    soundBtn.addEventListener('click', () => {{
        isMuted = !isMuted;
        localStorage.setItem('assistant_muted', isMuted);
        updateSoundButton();
        if (isMuted) {{
            window.speechSynthesis.cancel();
        }}
    }});

    function updateSoundButton() {{
        if (isMuted) {{
            soundBtn.innerText = '🔇';
            soundBtn.style.background = '#f1f1f1';
            soundBtn.style.borderColor = '#ccc';
        }} else {{
            soundBtn.innerText = '🔊';
            soundBtn.style.background = '#e8f5e9';
            soundBtn.style.borderColor = '#2E7D32';
        }}
    }}

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {{
        statusTxt.innerText = "Twoja przeglądarka nie obsługuje rozpoznawania mowy. Użyj Chrome lub Edge.";
        statusTxt.style.color = "#FF4B4B";
        micBtn.style.background = "#ccc";
        micBtn.disabled = true;
    }} else {{
        const recognition = new SpeechRecognition();
        recognition.lang = 'pl-PL';
        recognition.continuous = true;
        recognition.interimResults = true;
        recognition.maxAlternatives = 1;

        let isListening = false;

        micBtn.addEventListener('click', () => {{
            if (!isListening) {{
                recognition.start();
            }} else {{
                recognition.stop();
            }}
        }});

        recognition.onstart = () => {{
            isListening = true;
            statusTxt.innerText = "Słucham ciągle... Mów teraz (tryb ciągły).";
            statusTxt.style.color = "#FF4B4B";
            micBtn.style.background = "#FF0000";
            
            const style = document.createElement('style');
            style.id = 'pulse-style';
            style.innerHTML = `@keyframes pulse {{ 0% {{ transform: scale(1); box-shadow: 0 0 0 0 rgba(255, 0, 0, 0.5); }} 70% {{ transform: scale(1.08); box-shadow: 0 0 0 12px rgba(255, 0, 0, 0); }} 100% {{ transform: scale(1); box-shadow: 0 0 0 0 rgba(255, 0, 0, 0); }} }}`;
            document.head.appendChild(style);
            micBtn.style.animation = "pulse 1.5s infinite";
        }};

        recognition.onend = () => {{
            isListening = false;
            const pulseStyle = document.getElementById('pulse-style');
            if (pulseStyle) pulseStyle.remove();
            micBtn.style.animation = "";
            micBtn.style.background = "#FF4B4B";
            statusTxt.innerText = "Zakończono nasłuchiwanie. Kliknij mikrofon, aby mówić dalej.";
            statusTxt.style.color = "#555";
        }};

        recognition.onresult = (event) => {{
            let finalTranscript = '';
            for (let i = event.resultIndex; i < event.results.length; ++i) {{
                if (event.results[i].isFinal) {{
                    finalTranscript += event.results[i][0].transcript + ' ';
                }}
            }}
            if (finalTranscript) {{
                let current = textarea.value;
                if (current && !current.endsWith(' ') && !current.endsWith('\\n')) {{
                    current += ' ';
                }}
                textarea.value = current + finalTranscript;
                textarea.scrollTop = textarea.scrollHeight;
            }}
        }};

        recognition.onerror = (event) => {{
            if (event.error !== 'no-speech') {{
                statusTxt.innerText = "Błąd: " + event.error;
                statusTxt.style.color = "#FF4B4B";
            }}
        }};

        // Text-to-Speech logic with Auto-Mic activation after speaking ends
        const ttsMsg = {js_tts_msg};
        if (ttsMsg && !isMuted) {{
            window.speechSynthesis.cancel(); // Stop any pending speech
            const utterance = new SpeechSynthesisUtterance(ttsMsg);
            utterance.lang = 'pl-PL';
            utterance.rate = 1.05;
            
            utterance.onend = () => {{
                // Start listening automatically after speech is completed
                if (!isListening) {{
                    micBtn.click();
                }}
            }};
            
            window.speechSynthesis.speak(utterance);
        }}
    }}

    clearBtn.addEventListener('click', () => {{
        textarea.value = '';
    }});

    applyBtn.addEventListener('click', () => {{
        const text = textarea.value;
        const parentUrl = document.referrer || window.parent.location.href;
        const url = new URL(parentUrl);
        url.searchParams.set("voice_input", text);
        window.open(url.toString(), '_parent');
    }});

    textarea.addEventListener('keydown', (e) => {{
        if (e.ctrlKey && e.key === 'Enter') {{
            applyBtn.click();
        }}
    }});
    </script>
    """
    st.components.v1.html(html_code, height=220)
    st.caption("ℹ️ *Uwaga: Nagrywanie mowy (mikrofon) jest w pełni obsługiwane w Google Chrome oraz Microsoft Edge. Jeśli korzystasz z przeglądarki Opera, Brave lub Safari, mikrofon może nie reagować ze względu na ograniczenia tych przeglądarek – w takim przypadku możesz wpisać parametry ręcznie bezpośrednio w oknie powyżej i zatwierdzić zielonym przyciskiem lub Ctrl+Enter.*")


# ==========================================
# 3. INTERFEJS UŻYTKOWNIKA (FORMULARZ)
# ==========================================

if __name__ == "__main__" and st.runtime.exists():
    if "substrates" not in st.session_state:
        st.session_state.substrates = [
            {
                "id": 0,
                "area_name": "Cała inwestycja",
                "substrate_type": "jastrych cementowy"
            }
        ]
    if "active_sub_idx" not in st.session_state:
        st.session_state.active_sub_idx = 0
    if "saved_areas" not in st.session_state:
        st.session_state.saved_areas = {0}
    if "highlight_fields" not in st.session_state:
        st.session_state.highlight_fields = set()
    if "validation_error_msg" not in st.session_state:
        st.session_state.validation_error_msg = None

    # === VOICE INPUT PROCESSING (DISABLED) ===
    # if "voice_input" in st.query_params:
    #     voice_text = st.query_params["voice_input"]
    #     del st.query_params["voice_input"]
    #     
    #     parsed = parse_spoken_text(voice_text)
    #     if parsed:
    #         active_sub_idx = st.session_state.get("active_sub_idx", 0)
    #         active_id = 0
    #         if "substrates" in st.session_state and active_sub_idx < len(st.session_state.substrates):
    #             active_id = st.session_state.substrates[active_sub_idx]["id"]
    #         
    #         apply_parsed_values(parsed, active_id, active_sub_idx)
    #         
    #         # Format as key-value block to show in the text area
    #         formatted_lines = []
    #         if "substrate" in parsed:
    #             formatted_lines.append(f"podłoże: {parsed['substrate']}")
    #         if "flooring_type" in parsed:
    #             formatted_lines.append(f"okładzina: {parsed['flooring_type']}")
    #         if "area_m2" in parsed:
    #             formatted_lines.append(f"metraż: {parsed['area_m2']}")
    #         if "moisture" in parsed:
    #             formatted_lines.append(f"wilgotność: {parsed['moisture']}")
    #         if "heating_exists" in parsed:
    #             formatted_lines.append(f"ogrzewanie: {parsed['heating_exists']}")
    #             if "h_type" in parsed:
    #                 formatted_lines.append(f"typ ogrzewania: {parsed['h_type']}")
    #             if "heating_curing_done" in parsed:
    #                 formatted_lines.append(f"wygrzewanie: {parsed['heating_curing_done']}")
    #         if "strength_val" in parsed:
    #             labels = {1: "bardzo słabe", 2: "słabe", 3: "umiarkowanie słabe", 4: "umiarkowanie mocne", 5: "mocne"}
    #             formatted_lines.append(f"wytrzymałość: {labels.get(parsed['strength_val'])}")
    #         if "dodatkowe_informacje" in parsed:
    #             formatted_lines.append(f"dodatkowe informacje: {parsed['dodatkowe_informacje']}")
    #         if "dodatkowe_czynnosci" in parsed:
    #             formatted_lines.append(f"czynności przygotowawcze: {parsed['dodatkowe_czynnosci']}")
    #         
    #         if formatted_lines:
    #             st.session_state["voice_text_manual_input"] = "\n".join(formatted_lines)
    #         else:
    #             st.session_state["voice_text_manual_input"] = voice_text
    #             
    #         st.session_state["voice_success_msg"] = {
    #             "text": voice_text,
    #             "parsed": parsed
    #         }
    #         st.session_state["tts_msg"] = generate_voice_feedback(parsed, active_id)
    #     else:
    #         st.session_state["voice_text_manual_input"] = voice_text
    #         st.session_state["voice_success_msg"] = {
    #             "text": voice_text,
    #             "parsed": {}
    #         }
    #         st.session_state["tts_msg"] = "Nie zrozumiałam wypowiedzi. Spróbuj powtórzyć."
    #     st.rerun()

    # === SYNC MULTI-SUBSTRATE WIDGETS ===
    prev_active_sub_idx = st.session_state.get("active_sub_idx", 0)
    if "substrates" in st.session_state and prev_active_sub_idx < len(st.session_state.substrates):
        prev_sub = st.session_state.substrates[prev_active_sub_idx]
        prev_id = prev_sub["id"]
        if "data" not in prev_sub:
            prev_sub["data"] = {}
        for key, val in list(st.session_state.items()):
            if key.endswith(f"_{prev_id}"):
                base_key = key[:-len(str(prev_id)) - 1]
                prev_sub["data"][base_key] = val
        if f"area_name_{prev_id}" in st.session_state:
            prev_sub["area_name"] = st.session_state[f"area_name_{prev_id}"]
        if f"input_substrate_{prev_id}" in st.session_state:
            prev_sub["substrate_type"] = st.session_state[f"input_substrate_{prev_id}"]

    if "substrates" in st.session_state:
        for sub in st.session_state.substrates:
            sub_id = sub["id"]
            for key, val in sub.get("data", {}).items():
                if key.startswith("img_"):
                    continue
                full_key = f"{key}_{sub_id}"
                if full_key not in st.session_state:
                    st.session_state[full_key] = val
    # ====================================

    col_title, col_reset = st.columns([3, 1], vertical_alignment="center")
    with col_title:
        st.title("🛠️ WAKOL Doradca Technologiczny")
        st.caption("Dobór technologii przygotowania podłoża i klejenia okładzin WAKOL • protokół oględzin • kosztorys materiałowy. Zalecenia mają charakter informacyjny – Loba-Wakol Polska nie ponosi odpowiedzialności za inwestycje, na których oględzin nie przeprowadził pracownik Loba-Wakol.")
    with col_reset:
        render_zglos_uwage()
        if st.button("🔄 Wyczyść formularz", use_container_width=True):
            st.session_state.clear()
            st.query_params.clear()
            
            # Re-initialize substrates list
            st.session_state.substrates = [
                {
                    "id": 0,
                    "area_name": "Cała inwestycja",
                    "substrate_type": "jastrych cementowy"
                }
            ]
            st.session_state.active_sub_idx = 0
            st.session_state.saved_areas = {0}
            
            # Explicit defaults for top parameters to override browser cache
            st.session_state["input_nazwa_klienta"] = "Jan Kowalski"
            st.session_state["input_miejscowosc"] = "Huta Dłutowska"
            st.session_state["input_adres"] = "ul. Pabianicka 15"
            st.session_state["input_autor"] = "Przemysław Tyszko"
            st.session_state["input_data_badania"] = date.today()
            st.session_state["input_tryb"] = "Wersja Ogólna (Automatyczna)"
            st.session_state["input_firma"] = "Wakol"
            st.session_state["input_flooring_type"] = "deska warstwowa"
            st.session_state["input_klej_typ"] = "bezprzesuwny"
            st.session_state["input_lvt_bottom_type"] = "Winyl ze zintegrowanym spodem korkowym"
            st.session_state["input_parkiet_pattern"] = "na dziko (okrętowy / dziki)"
            st.session_state["input_zakres_obszaru"] = "cała inwestycja"
            
            # Substrate characteristics for the first area (id = 0)
            st.session_state["input_substrate_0"] = "jastrych cementowy"
            st.session_state["area_name_0"] = "Cała inwestycja"
            st.session_state["input_area_m2_0"] = None
            st.session_state["input_substrate_age_val_0"] = None
            st.session_state["input_heating_exists_0"] = "NIE"
            st.session_state["input_h_type_0"] = "wodne klasyczne"
            st.session_state["input_bruzdowane_wybor_0"] = "masa samorozlewna"
            st.session_state["input_heating_curing_done_0"] = "NIE"
            
            # Moisture values
            st.session_state["moisture_val_0"] = None
            st.session_state["jastrych_moisture_val_0"] = None
            st.session_state["already_lev_moisture_0"] = None
            st.session_state["masa_moisture_radio_0"] = None
            st.session_state["podklad_moisture_radio_0"] = None
            st.session_state["emissions_test_val_0"] = None
            st.session_state["em_test_val_0"] = None
            
            # Additional preparation
            st.session_state["local_lev_0"] = "NIE"
            st.session_state["ll_kg_0"] = None
            st.session_state["ll_plast_0"] = "NIE"
            st.session_state["needs_lev_radio_0"] = "NIE"
            st.session_state["already_lev_radio_0"] = "NIE"
            st.session_state["holes_radio_0"] = "NIE"
            st.session_state["holes_plast_0"] = "NIE"
            st.session_state["input_h_depth_0"] = None
            st.session_state["input_h_width_0"] = None
            st.session_state["input_h_length_0"] = None
            st.session_state["input_cracks_pek_0"] = "NIE"
            st.session_state["input_pek_meters_0"] = None
            st.session_state["input_cracks_klaw_0"] = "NIE"
            st.session_state["input_klaw_meters_0"] = None
            st.session_state["input_dilatations_obw_ok_0"] = "TAK"
            st.session_state["input_ventilation_type_0"] = None
            st.session_state["input_dodatkowe_informacje_0"] = ""
            st.session_state["input_dodatkowe_czynnosci_0"] = ""
            
            # Sub-keys for different leveling modes
            st.session_state["dry_res_lev_0"] = "NIE"
            st.session_state["dry_res_thick_0"] = None
            st.session_state["dry_res_szpachl_0"] = "NIE"
            st.session_state["lvt_already_lev_0"] = "NIE"
            st.session_state["lvt_lev_thick_0"] = None
            st.session_state["lvt_lev_mesh_0"] = "bez siatki"
            st.session_state["lev_thick_demo_0"] = None
            st.session_state["lev_mesh_demo_0"] = "bez siatki"
            st.session_state["lev_thick_other_0"] = None
            st.session_state["lev_mesh_other_0"] = "bez siatki"
            st.session_state["adhesive_res_0"] = "NIE"
            st.session_state["whole_fl_0"] = "NIE"
            st.session_state["whole_rp_0"] = "NIE"
            st.session_state["cork_rubber_mat_0"] = "NIE"
            st.session_state["local_fl_0"] = "NIE"
            st.session_state["lf_m2_0"] = None
            st.session_state["lf_reason_0"] = ""
            st.session_state["h_depth_f_0"] = None
            st.session_state["h_width_f_0"] = None
            st.session_state["h_length_f_0"] = None
            
            # Climate and strength
            st.session_state["input_temp_air"] = None
            st.session_state["input_hum_air"] = None
            st.session_state["strength_val_slider_0"] = 3
            st.session_state["input_test_hammer_0"] = ""
            st.session_state["input_test_ripper_0"] = ""
            st.session_state["input_test_brush_0"] = ""
            for i in range(6):
                st.session_state[f"p_{i}_0"] = None
            st.session_state["presso_liczba_0"] = 2
            st.rerun()
    st.markdown("""
        <style>
            [data-testid="stVirtualDropdown"] {
                margin-top: 6px !important;
            }
            div[data-baseweb="popover"] {
                margin-top: 6px !important;
            }
            [data-testid="stVirtualDropdown"] > div {
                max-height: 450px !important;
                padding-top: 6px !important;
                padding-bottom: 6px !important;
            }
            div[data-baseweb="popover"] > div {
                max-height: 450px !important;
                padding-top: 6px !important;
                padding-bottom: 6px !important;
            }
            /* Stylizacja nagłówka expandera */
            [data-testid="stExpander"] details summary {
                background-color: #f1f3f5 !important;
                border: 1px solid #ced4da !important;
                border-radius: 8px !important;
                transition: background-color 0.2s ease !important;
            }
            [data-testid="stExpander"] details summary:hover {
                background-color: #e9ecef !important;
            }
            [data-testid="stExpander"] details summary,
            [data-testid="stExpander"] details summary span,
            [data-testid="stExpander"] details summary p {
                font-weight: 800 !important;
                color: #212529 !important;
                font-size: 1.05rem !important;
            }
        </style>
    """, unsafe_allow_html=True)

    # === RENDER VOICE ASSISTANT (DISABLED) ===
    # active_sub_idx = st.session_state.get("active_sub_idx", 0)
    # active_id = 0
    # if "substrates" in st.session_state and active_sub_idx < len(st.session_state.substrates):
    #     active_id = st.session_state.substrates[active_sub_idx]["id"]
    # render_voice_assistant(active_id)

    with st.container():
        col1, col2 = st.columns(2)
        with col1:
            nazwa_klienta = st.text_input("Nazwa Klienta", "Jan Kowalski", key="input_nazwa_klienta")
            miejscowosc = st.text_input("Miejscowość", "Huta Dłutowska", key="input_miejscowosc")
            adres = st.text_input("Ulica i nr", "ul. Pabianicka 15", key="input_adres")
        with col2:
            autor = st.text_input("Autor protokołu", "Przemysław Tyszko", key="input_autor")
            data_badania = st.date_input("Data badania", date.today(), key="input_data_badania")

    st.divider()
    tryb = st.radio("Wybierz tryb pracy aplikacji:", ["Wersja Ogólna (Automatyczna)", "Wersja PRO (Ręczna)"], horizontal=True, key="input_tryb")
    st.divider()

    if tryb == "Wersja PRO (Ręczna)":
        render_wersja_pro(nazwa_klienta, miejscowosc, adres, autor, data_badania)
        st.stop()


    if SHOW_OTHER_BRANDS:
        st.markdown("---")
        firma = st.radio("🏢 Wybierz firmę:", ["Wakol", "Mapei", "Uzin"], horizontal=True, key="input_firma")
    else:
        firma = "Wakol"  # Mapei i Uzin ukryte – patrz SHOW_OTHER_BRANDS na początku pliku
    if firma == "Mapei":
        PRODUCTS = PRODUCTS_MAPEI
    elif firma == "Uzin":
        PRODUCTS = PRODUCTS_UZIN
    else:
        PRODUCTS = PRODUCTS_WAKOL
    st.markdown("---")

    flooring_options = ["deska warstwowa", "podłoga laminowana", "lity parkiet", "mozaika drewniana", "deska lita", "wykładzina dywanowa", "pcv w rolce", "lvt cienkie", "lvt grube z twardym rdzeniem"]
    curr_flooring = st.session_state.get("input_flooring_type", "deska warstwowa")
    flooring_idx = flooring_options.index(curr_flooring) if curr_flooring in flooring_options else 0
    flooring_type = st.selectbox("Wybierz rodzaj okładziny (Sekcja):", flooring_options, index=flooring_idx, key="input_flooring_type", format_func=lambda x: "lvt grube z twardym rdzeniem (np. SPC)" if x == "lvt grube z twardym rdzeniem" else x)

    if "prev_flooring_type" not in st.session_state:
        st.session_state.prev_flooring_type = flooring_type
    if st.session_state.prev_flooring_type != flooring_type:
        st.session_state.prev_flooring_type = flooring_type
        st.session_state["input_klej_typ"] = "bezprzesuwny"

    klej_typ = "bezprzesuwny"
    lvt_bottom_type = None
    parkiet_pattern = None
    szpachlowanie_laczen = "NIE"
    if flooring_type in ["deska warstwowa", "podłoga laminowana", "lity parkiet", "mozaika drewniana", "deska lita"]:  # LVT grube – klej dobierany automatycznie
        default_klej_idx = 1
        _kotwica("input_klej_typ")
        klej_typ = st.radio("Rodzaj kleju:", ["elastyczny", "bezprzesuwny"], index=default_klej_idx, horizontal=True, key="input_klej_typ")
        if flooring_type == "podłoga laminowana" and klej_typ == "elastyczny":
            st.warning("⚠️ **Podłogę laminowaną klei się wyłącznie klejem bezprzesuwnym (WAKOL PU 225).** Protokół zostanie przygotowany z klejem bezprzesuwnym.")
        if flooring_type == "podłoga laminowana":
            klej_typ = "bezprzesuwny"
        active_sub_idx = st.session_state.get("active_tab", 0)
        if "substrates" in st.session_state and active_sub_idx < len(st.session_state.substrates):
            sub = st.session_state.substrates[active_sub_idx]
            sub_id = sub["id"]
            temp_sub = st.session_state.get(f"input_substrate_{sub_id}", sub["substrate_type"])
            temp_already_levelled = st.session_state.get(f"already_levelled_{sub_id}", "NIE")
            temp_needs_levelling = st.session_state.get(f"needs_levelling_{sub_id}", "NIE")
            temp_strength = st.session_state.get(f"strength_val_slider_{sub_id}", 3)
            is_mass = (temp_sub == "masa samorozlewna" or temp_already_levelled == "TAK") and temp_needs_levelling == "NIE"
            if is_mass and flooring_type == "podłoga laminowana" and temp_strength == 3:
                st.warning("⚠️ **Brak możliwości klejenia podłogi laminowanej na masie C20.** Wymagany byłby klej elastyczny, a laminat klei się wyłącznie klejem bezprzesuwnym. Montaż jedynie na pływająco albo po uzbrojeniu podłoża matą flizelinową lub płytą RP (👉 sekcji „🛠️ Dodatkowe czynności przygotowawcze”, punkt 4b lub 4aa).")
            if is_mass and klej_typ != "elastyczny" and flooring_type != "podłoga laminowana":
                if temp_strength == 3:
                    st.error("🚨 **WYMAGANA ZMIANA:** Z uwagi na wytrzymałość masy (C20) pod tę okładzinę wymagany jest klej elastyczny! Zmień opcję powyżej na **elastyczny**.")
                elif temp_strength == 4 and flooring_type in ["deska lita", "lity parkiet", "mozaika drewniana"]:
                    st.error("🚨 **WYMAGANA ZMIANA:** Z uwagi na wytrzymałość masy (C25) pod tę okładzinę wymagany jest klej elastyczny! Zmień opcję powyżej na **elastyczny**.")
    if flooring_type == "lvt grube z twardym rdzeniem":
        lvt_bottom_type = st.radio("Rodzaj spodu LVT:", ["Winyl ze zintegrowanym spodem korkowym", "Winyl na homogenicznym spodzie", "Winyl na piankowym spodzie"], horizontal=True, key="input_lvt_bottom_type")
        if lvt_bottom_type == "Winyl na piankowym spodzie":
            st.warning("⚠️ **Brak możliwości klejenia tego typu okładziny; montaż jedynie na pływająco.**")

    st.markdown(f"### Wywiad Techniczny dla: **{flooring_type.upper()}**")

    # Zakres oceny podłoża
    zakres_obszaru = st.radio(
        "Zakres oceny podłoża (Obszar inwestycji):",
        ["cała inwestycja", "podział na sekcje"],
        horizontal=True,
        key="input_zakres_obszaru"
    )

    # Inicjalizacja / Korekta obszarów w zależności od wybranego zakresu
    if zakres_obszaru == "cała inwestycja":
        if len(st.session_state.substrates) > 1:
            st.session_state.substrates = [st.session_state.substrates[0]]
            st.session_state.active_sub_idx = 0
            st.rerun()
    else: # podział na sekcje
        if len(st.session_state.substrates) == 1 and st.session_state.substrates[0]["area_name"] == "Cała inwestycja":
            st.session_state.substrates[0]["area_name"] = "Obszar 1"
            st.rerun()

    active_sub_idx = st.session_state.get("active_sub_idx", 0)
    if active_sub_idx >= len(st.session_state.substrates):
        active_sub_idx = 0
        st.session_state.active_sub_idx = 0
    active_id = st.session_state.substrates[active_sub_idx]["id"]

    if zakres_obszaru == "cała inwestycja":
        st.session_state.substrates[0]["area_name"] = "Cała inwestycja"
    else:
        st.markdown("<h4 style='font-weight: bold;'>Obszary, sekcje, podłoża w inwestycji</h4>", unsafe_allow_html=True)
        col_sel, col_add, col_del = st.columns([2, 1, 1], vertical_alignment="bottom")
        with col_sel:
            area_name = st.text_input(
                "Wpisz obszar podłoża do edycji:",
                value=st.session_state.substrates[active_sub_idx]["area_name"],
                key=f"area_name_{active_id}"
            )
            st.session_state.substrates[active_sub_idx]["area_name"] = area_name
                
        with col_add:
            if st.button("➕ Dodaj kolejny obszar", use_container_width=True):
                new_id = max(s["id"] for s in st.session_state.substrates) + 1  # unikalny także po usunięciu obszaru
                prev_id = active_id
                
                # Mark current area as saved since we are adding a new one
                if "saved_areas" not in st.session_state:
                    st.session_state.saved_areas = set()
                st.session_state.saved_areas.add(prev_id)
                
                # Save current area data
                prev_sub = st.session_state.substrates[active_sub_idx]
                if "data" not in prev_sub:
                    prev_sub["data"] = {}
                for key, val in list(st.session_state.items()):
                    if key.endswith(f"_{prev_id}"):
                        base_key = key[:-len(str(prev_id)) - 1]
                        prev_sub["data"][base_key] = val
                
                # Copy all session state keys of the current substrate to the new one!
                for key, val in list(st.session_state.items()):
                    if key.endswith(f"_{prev_id}"):
                        base_key = key[:-len(str(prev_id)) - 1]
                        if base_key in ["area_name", "input_substrate"] or base_key.startswith("img_"):
                            continue # Do NOT copy area name, substrate selection, or file uploaders
                        st.session_state[f"{base_key}_{new_id}"] = val
                        
                st.session_state.pop(f"area_name_{new_id}", None)
                st.session_state.pop(f"input_substrate_{new_id}", None)
                st.session_state.substrates.append({
                    "id": new_id,
                    "area_name": "",
                    "substrate_type": None
                })
                st.session_state.active_sub_idx = len(st.session_state.substrates) - 1  # pozycja nowego obszaru na liście (nie jego numer)
                st.rerun()
                
        with col_del:
            if len(st.session_state.substrates) > 1:
                if st.button("🗑️ Usuń ten obszar", use_container_width=True):
                    st.session_state.substrates.pop(active_sub_idx)
                    st.session_state.active_sub_idx = max(0, active_sub_idx - 1)
                    st.rerun()
                    
        st.write("👉 **Kliknij w obszar, aby uzupełnić dane:**")
        sub_options = range(len(st.session_state.substrates))
        def sub_format(i):
            sub = st.session_state.substrates[i]
            sub_id = sub["id"]
            current_type = st.session_state.get(f"input_substrate_{sub_id}", sub["substrate_type"])
            current_name = st.session_state.get(f"area_name_{sub_id}", sub["area_name"])
            display_name = current_name if current_name else f"Obszar {sub_id + 1}"
            return f"{display_name} ({current_type})"
            
        chosen_idx = st.radio(
            "Wybierz obszar:",
            options=sub_options,
            index=active_sub_idx,
            format_func=sub_format,
            horizontal=True,
            key="active_sub_radio",
            label_visibility="collapsed"
        )
        if chosen_idx != active_sub_idx:
            source_id = st.session_state.substrates[active_sub_idx]["id"]
            target_id = st.session_state.substrates[chosen_idx]["id"]
            
            if "saved_areas" not in st.session_state:
                st.session_state.saved_areas = set()
            st.session_state.saved_areas.add(source_id)
            
            for key, val in list(st.session_state.items()):
                if key.endswith(f"_{source_id}"):
                    base_key = key[:-len(str(source_id)) - 1]
                    if base_key in ["area_name", "input_substrate"] or base_key.startswith("img_"):
                        continue
                    
                    target_key = f"{base_key}_{target_id}"
                    source_val = val
                    target_val = st.session_state.get(target_key)
                    
                    # Puste = naprawdę nieuzupełnione. Odpowiedź „NIE” albo wytrzymałość 3 to świadomy wybór – nie nadpisujemy jej danymi z innego obszaru.
                    is_target_empty = (
                        target_val is None or 
                        target_val == "" or 
                        target_val == []
                    )
                    
                    if target_id not in st.session_state.saved_areas or is_target_empty:
                        is_source_filled = (
                            source_val is not None and 
                            source_val != "" and 
                            source_val != []
                        )
                        if is_source_filled:
                            st.session_state[target_key] = source_val
                            
            st.session_state.active_sub_idx = chosen_idx
            st.rerun()
        
    st.markdown("---")

    options = ["jastrych cementowy", "jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)", "płyta fundamentowa", "podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "płytki ceramiczne", "masa samorozlewna", "strefy mokre"]
    curr_substrate = st.session_state.get(f"input_substrate_{active_id}", st.session_state.substrates[active_sub_idx].get("substrate_type"))
    sub_index = options.index(curr_substrate) if curr_substrate in options else None
    
    if "input_substrate" in st.session_state.get("highlight_fields", set()):
        sub_lbl = ":red[1. Rodzaj podłoża:]"
    else:
        sub_lbl = "1. Rodzaj podłoża:"
        
    _kotwica("input_substrate")
    substrate = st.selectbox(
        sub_lbl,
        options,
        index=sub_index,
        placeholder="Wybierz rodzaj podłoża...",
        key=f"input_substrate_{active_id}"
    )
    st.session_state.substrates[active_sub_idx]["substrate_type"] = substrate

    if flooring_type == "lity parkiet" and substrate == "suchy jastrych (knauf, fermacell itp.)":
        parkiet_pattern = st.radio("Wzór układania parkietu:", ["na dziko (okrętowy / dziki)", "inny (jodełka, kostka itp.)"], horizontal=True, key=f"input_parkiet_pattern_{active_id}")

    masa_class = None

    _force_levelling = False
    _force_holes = False
    has_adhesive_residues = False

    if substrate in ["podłoże drewniane (parkiet, deska)", "płytki ceramiczne"]:
        if "substrate_stable" in st.session_state.get("highlight_fields", set()):
            st.markdown("<span style='color:red; font-weight:bold;'>1a. Czy podłoże jest stabilnie związane z podkładem?</span>", unsafe_allow_html=True)
            stable_lbl = ":red[Stabilność podłoża:]"
        else:
            st.write("1a. Czy podłoże jest stabilnie związane z podkładem?")
            stable_lbl = "Stabilność podłoża:"
        stable_index = None if substrate == "podłoże drewniane (parkiet, deska)" else 0
        _kotwica("substrate_stable")
        substrate_stable = st.radio(stable_lbl, ["TAK", "NIE"], index=stable_index, horizontal=True, key=f"substrate_stable_{active_id}")
        if substrate_stable == "NIE":
            ceramic_action = None
            if substrate == "płytki ceramiczne":
                st.warning("⚠️ Podłoże ceramiczne nie jest stabilnie związane z podkładem.")
                ceramic_action = st.radio(
                    "Wybierz sposób postępowania:",
                    ["Konieczność skucia całości", "Skucie luźnych fragmentów i zaszpachlowanie ubytków"],
                    key=f"ceramic_action_{active_id}"
                )
            demolition_kind = get_demolition_stop_kind(substrate, substrate_stable, ceramic_action)
            if demolition_kind:
                # Scenariusz kończy się komunikatem – brak możliwości klejenia na niestabilnym podłożu
                st.error(DEMOLITION_STOP_MESSAGES[demolition_kind])
                if zakres_obszaru == "cała inwestycja":
                    if st.button(f"GENERUJ PROTOKÓŁ OGLĘDZIN DLA: {flooring_type.upper()}", type="primary", use_container_width=True, key="demolition_generate_btn"):
                        st.session_state["demolition_generated"] = True
                    if st.session_state.get("demolition_generated", False):
                        render_demolition_protocol(nazwa_klienta, miejscowosc, adres, autor, data_badania, flooring_type, substrate, demolition_kind, firma)
                    st.stop()
            else:
                st.info("ℹ️ Skucie luźnych fragmentów ceramicznych i zaszpachlowanie powstałych ubytków.")
                _force_holes = True

    st.session_state.pop("demolition_generated", None)
    area_m2 = st.number_input("Powierzchnia inwestycji (m²):", min_value=0.0, step=1.0, format="%.1f", value=st.session_state.get(f"input_area_m2_{active_id}"), key=f"input_area_m2_{active_id}")
    substrate_age_val = st.number_input("Wiek podłoża (liczba miesięcy):", min_value=0.0, step=0.5, format="%.1f", value=None, key=f"input_substrate_age_val_{active_id}")

    st.write("2. Czy jest instalacja ogrzewania podłogowego?")
    default_heating = st.session_state.get(f"input_heating_exists_{active_id}", "NIE")
    heating_index = 0 if default_heating == "TAK" else 1
    heating_exists = st.radio("Ogrzewanie:", ["TAK", "NIE"], index=heating_index, horizontal=True, key=f"input_heating_exists_{active_id}")
    heating_info = ""; heating_curing_done = None; h_type = None; bruzdowane_wybor = None
    if heating_exists == "TAK":
        if substrate == "suchy jastrych (knauf, fermacell itp.)":
            heating_options = ["elektryczne (powierzchniowe)", "elektryczne (głębokie)", "w suchej zabudowie"]
        else:
            heating_options = ["wodne klasyczne", "bruzdowane", "elektryczne (powierzchniowe)", "elektryczne (głębokie)"]
            if substrate == "płyta fundamentowa":
                heating_options.append("płyta fundamentowa grzewcza")
        
        col_h, col_b = st.columns([12, 1], vertical_alignment="bottom")
        with col_h:
            curr_h_type = st.session_state.get(f"input_h_type_{active_id}", heating_options[0])
            h_type_idx = heating_options.index(curr_h_type) if curr_h_type in heating_options else 0
            h_type = st.selectbox("Typ ogrzewania:", heating_options, index=h_type_idx, key=f"input_h_type_{active_id}")
        with col_b:
            if h_type == "wodne klasyczne":
                info_bulb(
                    key="h_type_classic",
                    title="Wodna instalacja ogrzewania (klasyczna)",
                    description="**Instalacja wodna klasyczna** – rurki zatopione w jastrychu.\n\nMinimalna grubość jastrychu nad rurkami wynosi **3 centymetry**.",
                    image_path="wodna_instalacja_ogrzewania.jpg"
                )
            elif h_type == "bruzdowane":
                info_bulb(
                    key="h_type_bruzdowane",
                    title="Ogrzewanie podłogowe bruzdowane",
                    description="**Ogrzewanie bruzdowane** jest ogrzewaniem wtórnym, wykonanym poprzez wyfrezowanie bruzd i umieszczenie instalacji w istniejącym już jastrychu.\n\nKonsekwencją tego jest to, że rurka będąca elementem grzewczym znajduje się nienormatywnie blisko powierzchni jastrychu, niosąc tym samym ryzyko punktowego przegrzania okładziny.\n\nProces bruzdowania jastrychu znacząco **obniża wartości wytrzymałości** jastrychu, szczególnie jego **nośność**.\n\nW związku z tym jastrych z zainstalowaną bruzdowaną instalacją ogrzewania podłogowego **wymaga dodatkowych czynności przygotowawczych** przed montażem okładziny.",
                    image_path=["ogrzewanie_bruzdowane_1.jpg", "ogrzewanie_bruzdowane_2.png", "ogrzewanie_bruzdowane_3.png"]
                )
            elif h_type == "elektryczne (powierzchniowe)":
                info_bulb(
                    key="h_type_elek_pow",
                    title="Elektryczne ogrzewanie powierzchniowe",
                    description="**Ogrzewanie elektryczne powierzchniowe** – instalacja znajduje się na siatce, która umożliwia zatopienie instalacji i zespolenie jej tym samym z podłożem.",
                    image_path=["ogrzewanie_elektryczne_powierzchniowe_1.png", "ogrzewanie_elektryczne_powierzchniowe_2.png"]
                )
            elif h_type == "elektryczne (głębokie)":
                info_bulb(
                    key="h_type_elek_gleb",
                    title="Elektryczne ogrzewanie głębokie",
                    description="**Elektryczne ogrzewanie głębokie** – instalacja ogrzewania podłogowego elektrycznego zatopiona w jastrychu bądź znajdująca się pod jastrychem, w postaci folii albo przewodów.",
                    image_path=["ogrzewanie_elektryczne_glebokie_1.png", "ogrzewanie_elektryczne_glebokie_2.png"]
                )
            elif h_type == "w suchej zabudowie":
                info_bulb(
                    key="h_type_sucha_zab",
                    title="Ogrzewanie w suchej zabudowie",
                    description="**Instalacja w suchej zabudowie** – wymaga przykrycia płytą jastrychową montowaną na zakładkę, gdzie płyty klejone są także do siebie.",
                    image_path=["ogrzewanie_sucha_zabudowa_1.jpg", "ogrzewanie_sucha_zabudowa_2.jpg"]
                )
        if h_type == "bruzdowane":
            if flooring_type == "lvt cienkie":
                bruzdowane_wybor = "masa samorozlewna"
                st.info("Przy LVT cienkim i ogrzewaniu bruzdowanym wymagana jest masa samorozlewna — technologia ustawiona automatycznie.")
            elif firma == "Uzin":
                bruzdowane_wybor = "masa samorozlewna"
                st.info("Dla marki Uzin technologia przygotowania podłoża (zalanie bruzd KR 417, mata zbrojąca RR 201 i masa samopoziomująca NC 170) jest określona jednoznacznie.")
            else:
                bruzdowane_wybor = st.radio("Wybierz technologię (ogrzewanie bruzdowane):", ["masa samorozlewna", "płyta poliestrowa"], horizontal=True, key=f"input_bruzdowane_wybor_{active_id}")

        if h_type not in ["bruzdowane", "elektryczne (powierzchniowe)"] and substrate != "suchy jastrych (knauf, fermacell itp.)":
            st.write("❓ Czy został przeprowadzony pełen proces wygrzewania zgodnie z protokołem?")
            default_curing = st.session_state.get(f"input_heating_curing_done_{active_id}", "NIE")
            curing_index = 0 if default_curing == "TAK" else 1
            heating_curing_done = st.radio("Proces wygrzewania:", ["TAK", "NIE"], index=curing_index, horizontal=True, key=f"input_heating_curing_done_{active_id}")
            if heating_curing_done == "NIE":
                st.warning("⚠️ **Uwaga:** Zgodnie z wytycznymi technicznymi i normami posadzkarskimi, przed przystąpieniem do dalszych prac na podłożu z ogrzewaniem wodnym wymagany jest pełen proces wygrzewania jastrychu udokumentowany protokołem. Brak wygrzewania jastrychu przed montażem okładziny stwarza wysokie ryzyko uszkodzenia posadzki.")
        else:
            heating_curing_done = "NIE DOTYCZY"
        mapping = {"wodne klasyczne": "instalacja ogrzewania podłogowego wodna, klasyczna", "bruzdowane": "instalacja ogrzewania podłogowego wodna, bruzdowana", "w suchej zabudowie": "instalacja ogrzewania podłogowego wodna, w suchej zabudowie", "elektryczne (powierzchniowe)": "instalacja ogrzewania podłogowego elektryczna, powierzchniowa", "elektryczne (głębokie)": "instalacja ogrzewania podłogowego elektryczna, umieszczona głęboko w podłożu", "płyta fundamentowa grzewcza": "ogrzewanie realizowane poprzez płytę fundamentową grzewczą"}
        heating_info = mapping.get(h_type, h_type)

    podklad_moisture = None
    if substrate == "masa samorozlewna":
        if "podklad_moisture_radio" in st.session_state.get("highlight_fields", set()):
            st.markdown("<span style='color:red; font-weight:bold;'>2a. Ocena wilgotności podkładu pod masą:</span>", unsafe_allow_html=True)
            podklad_lbl = ":red[Wilgotność podkładu:]"
        else:
            st.write("2a. Ocena wilgotności podkładu pod masą:")
            podklad_lbl = "Wilgotność podkładu:"
        _kotwica("podklad_moisture_radio")
        podklad_moisture = st.radio(podklad_lbl, ["suchy", "mokry"], index=None, horizontal=True, key=f"podklad_moisture_radio_{active_id}")

    # --- LOGIKA NORM I BARIER ---
    if substrate == "płyta fundamentowa":
        limit = 1.5 if heating_exists == "TAK" else 1.8
        barrier_max = 3.0 if heating_exists == "TAK" else 5.0
    elif substrate in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"]:
        limit = 0.3 if heating_exists == "TAK" else 0.5
        barrier_max = 2.5 if heating_exists == "TAK" else 3.5
    else:
        limit = 1.5 if heating_exists == "TAK" else 1.8
        barrier_max = 3.0 if heating_exists == "TAK" else 5.0

    # --- WILGOTNOŚĆ PODŁOŻA + DECYZJA (zaraz po ogrzewaniu) ---
    emissions_test = None
    _substrate_no_moisture = substrate in ["podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "płytki ceramiczne", "suchy jastrych (knauf, fermacell itp.)"]

    # Pre-resolve already_levelled state from session state
    temp_already_levelled = "NIE"
    if substrate != "masa samorozlewna":
        if flooring_type == "lvt cienkie":
            temp_already_levelled = st.session_state.get(f'lvt_already_lev_{active_id}', "NIE")
        elif flooring_type in ["wykładzina dywanowa", "pcv w rolce"]:
            needs_lev_val = st.session_state.get(f'needs_lev_radio_{active_id}', "NIE")
            if needs_lev_val == "NIE":
                temp_already_levelled = st.session_state.get(f'already_lev_radio_{active_id}', "NIE")

    jastrych_moisture = None
    if temp_already_levelled == "TAK":
        moisture = st.session_state.get(f"already_lev_moisture_{active_id}")
        if not _substrate_no_moisture and substrate != "masa samorozlewna":
            if substrate == "płyta fundamentowa":
                jastrych_lbl = "3. Poziom wilgoci płyty fundamentowej pod masą (%)"
                if "jastrych_moisture_val" in st.session_state.get("highlight_fields", set()):
                    jastrych_lbl = f":red[{jastrych_lbl}]"
                _kotwica("jastrych_moisture_val")
                jastrych_moisture = st.number_input(jastrych_lbl, format="%.1f", value=st.session_state.get(f"jastrych_moisture_val_{active_id}"), key=f"jastrych_moisture_val_{active_id}")
                
                em_lbl = "3a. Badanie emisyjności pod masą (Higrometr/KRL):"
                if "em_test_val" in st.session_state.get("highlight_fields", set()):
                    em_lbl = f":red[{em_lbl}]"
                _kotwica("em_test_val")
                emissions_test = st.radio(em_lbl, ["pozytywny", "negatywny", "nie badano"], index=None, horizontal=True, key=f"em_test_val_{active_id}")
                if emissions_test == "nie badano":
                    st.error("⚠️ **Badanie emisyjności metodą KRL jest dla płyty fundamentowej obowiązkowe** – bez niego nie można wygenerować protokołu.")
            else:
                jastrych_lbl = "3. Poziom wilgoci jastrychu pod masą (CM %)"
                if "jastrych_moisture_val" in st.session_state.get("highlight_fields", set()):
                    jastrych_lbl = f":red[{jastrych_lbl}]"
                _kotwica("jastrych_moisture_val")
                jastrych_moisture = st.number_input(jastrych_lbl, format="%.1f", value=st.session_state.get(f"jastrych_moisture_val_{active_id}"), key=f"jastrych_moisture_val_{active_id}")
    elif _substrate_no_moisture:
        if substrate != "podłoże drewniane (parkiet, deska)":
            st.info("3. Poziom wilgoci podłoża — nie dotyczy tego rodzaju podłoża.")
        moisture = None
    elif substrate == "płyta fundamentowa":
        moisture_lbl = "3. Poziom wilgoci podłoża (%)"
        if "moisture_val" in st.session_state.get("highlight_fields", set()):
            moisture_lbl = f":red[{moisture_lbl}]"
        _kotwica("moisture_val")
        moisture = st.number_input(moisture_lbl, format="%.1f", value=st.session_state.get(f"moisture_val_{active_id}"), key=f"moisture_val_{active_id}")
        
        em_lbl = "3a. Badanie emisyjności (Higrometr/KRL):"
        if "emissions_test_val" in st.session_state.get("highlight_fields", set()):
            em_lbl = f":red[{em_lbl}]"
        _kotwica("emissions_test_val")
        emissions_test = st.radio(em_lbl, ["pozytywny", "negatywny", "nie badano"], index=None, horizontal=True, key=f"emissions_test_val_{active_id}")
        if emissions_test == "nie badano":
            st.error("⚠️ **Badanie emisyjności metodą KRL jest dla płyty fundamentowej obowiązkowe** – bez niego nie można wygenerować protokołu.")
    elif substrate == "masa samorozlewna":
        moisture_lbl = "3. Ocena wilgotności masy samorozlewnej:"
        if "masa_moisture_radio" in st.session_state.get("highlight_fields", set()):
            moisture_lbl = f":red[{moisture_lbl}]"
        _kotwica("masa_moisture_radio")
        moisture = st.radio(moisture_lbl, ["sucha", "mokra"], index=None, horizontal=True, key=f"masa_moisture_radio_{active_id}")
    else:
        moisture_lbl = "3. Poziom wilgoci podłoża (CM %)"
        if "moisture_val" in st.session_state.get("highlight_fields", set()):
            moisture_lbl = f":red[{moisture_lbl}]"
        _kotwica("moisture_val")
        moisture = st.number_input(moisture_lbl, format="%.1f", value=st.session_state.get(f"moisture_val_{active_id}"), key=f"moisture_val_{active_id}")

    decision_after_cure = None
    needs_drying_action = False
    is_moisture_high = False

    if temp_already_levelled == "TAK":
        if moisture is not None:
            if isinstance(moisture, str):
                mass_wet = ("ponadnormatywnie" in moisture or "mokry" in moisture or "mokra" in moisture)
            else:
                mass_wet = (moisture > 2.0)
        else:
            mass_wet = False
        jastrych_wet = (jastrych_moisture is not None and jastrych_moisture > limit)
        if substrate == "płyta fundamentowa" and emissions_test == "negatywny":
            jastrych_wet = True
        is_moisture_high = mass_wet or jastrych_wet
        if is_moisture_high:
            needs_drying_action = True
            decision_after_cure = "zapewnienie odpowiednich warunków do schnięcia"
            if mass_wet and not jastrych_wet:
                st.error("⚠️ **Błąd technologiczny:** Brak możliwości montażu okładziny z uwagi na nienormatywny poziom wilgoci w masie. **Konieczność doprowadzenia do normatywnego poziomu wilgoci!**")
            else:
                render_under_mass_ui(substrate, active_id)
        else:
            needs_drying_action = False
            decision_after_cure = None
    else:
        if moisture is not None:
            if isinstance(moisture, str):
                is_moisture_high = ("mokra" in moisture or "mokry" in moisture or "ponadnormatywnie" in moisture)
            else:
                is_moisture_high = (moisture > limit)
        if substrate == "masa samorozlewna" and podklad_moisture == "mokry":
            is_moisture_high = True
        if substrate == "płyta fundamentowa" and emissions_test == "negatywny":
            is_moisture_high = True  # negatywny KRL = płyta mokra

        if is_moisture_high:
            needs_drying_action = True
            if heating_exists == "TAK" and heating_curing_done != "NIE DOTYCZY":
                if h_type == "bruzdowane":
                    opt_dry = "zapewnienie podłożu odpowiednich warunków do schnięcia"
                elif heating_curing_done == "NIE":
                    opt_dry = "przeprowadzenie procesu wygrzewania"
                else:
                    opt_dry = "przeprowadzenie kolejnego, krótkiego procesu wygrzewania"
            else:
                opt_dry = "dalsze osuszanie"

            if heating_exists == "TAK" and heating_curing_done == "NIE":
                decision_after_cure = opt_dry
                st.warning("⚠️ **Brak możliwości wykonania bariery przeciwwilgociowej:** Ponieważ nie został przeprowadzony pełen proces wygrzewania jastrychu z ogrzewaniem podłogowym, przed montażem okładziny lub wykonaniem bariery konieczne jest przeprowadzenie procesu wygrzewania podłoża.")
            elif substrate == "płyta fundamentowa":
                if isinstance(moisture, (int, float)) and moisture > barrier_max:
                    st.warning(f"Płyta fundamentowa jest zbyt wilgotna na barierę. Konieczność doprowadzenia do poziomu wilgoci max. {barrier_max}%, a następnie wykonanie bariery przeciwwilgociowej.")
                    decision_after_cure = "osuszanie przed barierą"
                    needs_drying_action = True
                else:
                    st.info("ℹ️ Płyta fundamentowa jest zbyt wilgotna – zalecana bariera przeciwwilgociowa.")
                    decision_after_cure = "Wykonanie bariery przeciwwilgociowej"
                    needs_drying_action = False
            elif h_type == "bruzdowane":
                st.warning(f"Podłoże jest zbyt wilgotne. **Konieczność doprowadzenia do normatywnego poziomu wilgoci ({limit}% CM) przed przystąpieniem do dalszych prac!**")
                decision_after_cure = opt_dry
            elif substrate == "jastrych anhydrytowy":
                st.info(f"Dla jastrychu anhydrytowego nie ma możliwości wykonania bariery przeciwwilgociowej. **Konieczność doprowadzenia do normatywnego poziomu wilgoci ({limit}% CM)!**")
                decision_after_cure = opt_dry
            elif substrate == "masa samorozlewna":
                if podklad_moisture == "suchy" and moisture == "mokra":
                    st.error("⚠️ **Błąd technologiczny:** Brak możliwości montażu okładziny z uwagi na nienormatywny poziom wilgoci w masie. **Konieczność doprowadzenia do normatywnego poziomu wilgoci!**")
                else:
                    render_under_mass_ui(substrate, active_id)
                decision_after_cure = opt_dry
            else:
                if isinstance(moisture, (int, float)) and moisture <= barrier_max:
                    if substrate == "płyta fundamentowa" and emissions_test == "negatywny" and moisture <= limit:
                        st.info(f"ℹ️ Wynik badania emisyjności (KRL) jest negatywny – płyta jest zbyt wilgotna. Poziom wilgoci ({moisture}% CM) nie przekracza limitu dla wykonania bariery odcinającej ({barrier_max}% CM). Wybierz sposób postępowania:")
                    else:
                        st.info(f"ℹ️ Poziom wilgoci podłoża ({moisture}% CM) jest podwyższony względem normatywnego ({limit}% CM), ale nie przekracza dopuszczalnego limitu dla wykonania bariery odcinającej ({barrier_max}% CM). Wybierz sposób postępowania:")
                    decision_after_cure = st.radio("Postępowanie z podwyższoną wilgocią:", [opt_dry, "Wykonanie bariery przeciwwilgociowej"], horizontal=True, key=f"decision_radio_{active_id}")
                    needs_drying_action = (decision_after_cure != "Wykonanie bariery przeciwwilgociowej")
                else:
                    decision_after_cure = opt_dry
                    st.warning(f"⚠️ Poziom wilgoci podłoża ({moisture}% CM) przekracza dopuszczalny limit dla wykonania bariery odcinającej ({barrier_max}% CM). Jedyną opcją jest doprowadzenie podłoża do poziomu wilgotności poniżej tej wartości (poprzez dalsze osuszanie lub proces wygrzewania).")

    if substrate == "płyta fundamentowa" and temp_already_levelled != "TAK" and not is_moisture_high and emissions_test in ["pozytywny", "negatywny"]:
        st.info("ℹ️ Z uwagi na funkcję i grubość płyty fundamentowej zalecana jest bariera przeciwwilgociowa.")
        decision_after_cure = "Wykonanie bariery przeciwwilgociowej"

    # Pre-resolve leveling variables from session state for local leveling calculation
    temp_needs_levelling = "NIE"
    temp_leveling_thickness = 0
    temp_has_adhesive_residues = False

    if _force_levelling:
        temp_needs_levelling = "TAK"
        temp_leveling_thickness = st.session_state.get(f'lev_thick_demo_{active_id}')
        temp_has_adhesive_residues = st.session_state.get(f'adhesive_res_{active_id}', "NIE") == "TAK"
    elif h_type == "bruzdowane" and bruzdowane_wybor == "masa samorozlewna":
        temp_needs_levelling = "TAK"
        temp_leveling_thickness = 5
    elif substrate == "suchy jastrych (knauf, fermacell itp.)":
        temp_needs_levelling = st.session_state.get(f'dry_res_lev_{active_id}', "NIE")
        if temp_needs_levelling == "TAK":
            temp_leveling_thickness = st.session_state.get(f'dry_res_thick_{active_id}')
    elif substrate == "masa samorozlewna":
        temp_needs_levelling = st.session_state.get(f'needs_lev_radio_{active_id}', "NIE")
        if temp_needs_levelling == "TAK":
            temp_leveling_thickness = st.session_state.get(f'lev_thick_other_{active_id}')
    elif flooring_type == "lvt cienkie":
        lvt_already_val = st.session_state.get(f'lvt_already_lev_{active_id}', "NIE")
        if lvt_already_val == "TAK":
            temp_needs_levelling = "NIE"
        else:
            temp_needs_levelling = "TAK"
            temp_leveling_thickness = st.session_state.get(f'lvt_lev_thick_{active_id}')
    else:
        temp_needs_levelling = st.session_state.get(f'needs_lev_radio_{active_id}', "NIE")
        if temp_needs_levelling == "TAK":
            temp_leveling_thickness = st.session_state.get(f'lev_thick_other_{active_id}')

    if temp_leveling_thickness is None:
        temp_leveling_thickness = 0

    # 1. Local leveling
    local_leveling = "NIE"
    local_leveling_kg = None
    local_leveling_details = ""
    local_leveling_use_plasticizer = "NIE"

    # Dodatkowe czynności przygotowawcze section
    _sila = st.session_state.get(f"strength_val_slider_{active_id}", 3)
    _na_masie = (substrate == "masa samorozlewna" or temp_already_levelled == "TAK") and temp_needs_levelling == "NIE"
    _uzbrojone = st.session_state.get(f"whole_rp_{active_id}", "NIE") == "TAK" or st.session_state.get(f"whole_fl_{active_id}", "NIE") == "TAK"
    _do_zrobienia = []
    if _na_masie and not _uzbrojone and _sila in [1, 2]:
        _do_zrobienia.append("Masa poniżej C20 wymaga uzbrojenia – zaznacz **płytę RP (4aa)** lub **matę flizelinową (4b)**.")
    if _na_masie and not _uzbrojone and _sila == 3 and flooring_type == "podłoga laminowana":
        _do_zrobienia.append("Laminatu nie można kleić bezpośrednio na masie C20 – zaznacz **matę flizelinową (4b)** lub **płytę RP (4aa)**, albo przewidź montaż na pływająco.")
    _pola_w_sekcji = {"needs_lev_radio", "already_lev_radio", "already_lev_moisture", "lvt_lev_thick", "dry_res_thick", "lev_thick_other"}
    _blad_walidacji = str(st.session_state.get("validation_error_msg") or "")
    if _pola_w_sekcji & set(st.session_state.get("highlight_fields", set()) or set()):
        _do_zrobienia.append("Uzupełnij pole zaznaczone na czerwono (wyrównanie podłoża masą).")
    elif any(t in _blad_walidacji for t in ["Dodatkowe czynności", "Punkt 4", "punkt 4", "4aa", "4b"]):
        _do_zrobienia.append(_blad_walidacji.replace("⚠️ ", ""))
    if _do_zrobienia:
        st.error("👉 **TUTAJ – potrzebne zmiany w sekcji „🛠️ Dodatkowe czynności przygotowawcze” (rozwinięta poniżej):**\n\n" + "\n".join(f"- {t}" for t in _do_zrobienia))
    _etykieta_sekcji = ":red[**🛠️ Dodatkowe czynności przygotowawcze – ⚠️ WYMAGA UZUPEŁNIENIA**]" if _do_zrobienia else "🛠️ Dodatkowe czynności przygotowawcze"
    with st.expander(_etykieta_sekcji, expanded=bool(_do_zrobienia)):
        # 1. Local leveling (4.)
        if substrate != "suchy jastrych (knauf, fermacell itp.)":
            st.write("4. Czy wymagane jest miejscowe wyrównanie masą szpachlową?")
            col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
            with col_radio:
                local_leveling = st.radio("Miejscowe wyrównanie:", ["TAK", "NIE"], index=1, horizontal=True, key=f"local_lev_{active_id}")
            with col_bulb:
                info_bulb(
                    key="local_lev_bulb",
                    title="Miejscowe wyrównanie masą szpachlową",
                    description="**Miejscowe wyrównanie masą szpachlową** stosujemy w celu zniwelowania punktowych ubytków, zagłębień lub naprawy lokalnych uszkodzeń podłoża bez konieczności wylewania masy na całej powierzchni.",
                    image_path="miejscowe_szpachlowanie.jpg"
                )
            if local_leveling == "TAK":
                local_leveling_kg = st.number_input("Ilość masy szpachlowej Z 645 (kg):", min_value=0.0, value=None, key=f"ll_kg_{active_id}")
                if local_leveling_kg:
                    bags_ll = math.ceil(local_leveling_kg / 25)
                    st.info(f"Liczba worków Z 645: **{bags_ll} szt. po 25 kg**")
                    if firma != "Uzin":
                        wf_val = st.session_state.get(f'whole_fl_{active_id}', 'NIE')
                        if substrate == "podłoże z płyty OSB":
                            st_val = 5
                        elif substrate == "podłoże drewniane (parkiet, deska)":
                            st_val = 4
                        else:
                            st_val = st.session_state.get(f'strength_val_slider_{active_id}', 3)
                        temp_dane = {
                            'decision_after_cure': decision_after_cure,
                            'has_adhesive_residues': temp_has_adhesive_residues,
                            'strength_val': st_val,
                            'substrate': substrate,
                            'needs_levelling': temp_needs_levelling,
                            'leveling_thickness': temp_leveling_thickness,
                            'firma': firma
                        }
                        pu_used = will_use_pu_primer(temp_dane)
                        is_ps275 = (st_val == 1 and substrate not in ["jastrych anhydrytowy", "suchy jastrych (knauf, fermacell itp.)"])
                        default_no_plasticizer = (wf_val == "TAK" or (pu_used and not is_ps275))
                        default_index = 1 if default_no_plasticizer else 0
                        col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
                        with col_radio:
                            local_leveling_use_plasticizer = st.radio("Czy konieczne jest użycie plastyfikatora?", ["TAK", "NIE"], index=default_index, horizontal=True, key=f"ll_plast_{active_id}")
                        with col_bulb:
                            info_bulb(
                                key="ll_plast_bulb",
                                title="Kiedy używamy plastyfikatora?",
                                description="Plastyfikator dodany do masy znacząco poprawia jej parametry wytrzymałościowe. Uplastycznia masę i zwiększa przyczepność masy do różnych powierzchni.\n\n**Kiedy używamy plastyfikatora?**\n* kiedy rozciągamy masę do bardzo niskich grubości,\n* kiedy szpachlujemy powierzchnie charakteryzujące się słabą przyczepnością, jak plastik, metal, ceramika itp.,\n* kiedy uzupełniamy masą wypełnienia, w których znajdują się elastyczne przewody, peszle, rurki,\n* kiedy chcemy jednocześnie wzmocnić szpachlowany fragment.",
                                image_path=None
                            )
            st.divider()

        # 2. Whole leveling (4a.)
        leveling_thickness = 0
        already_levelled = "NIE"
        leveling_mesh = "bez siatki"
        needs_levelling = "NIE"

        if _force_levelling:
            st.info("Wyrównanie jest wymuszone po demontażu podłoża.")
            needs_levelling = "TAK"
            leveling_thickness = st.number_input("Planowana grubość masy po demontażu (mm):", min_value=0, value=None, key=f"lev_thick_demo_{active_id}")
            if substrate == "suchy jastrych (knauf, fermacell itp.)":
                st.info("ℹ️ Wylewanie masy na suchym jastrychu wymaga uzbrojenia siatką AR 150 zaszpachlowaną masą szpachlową z plastyfikatorem.")
                leveling_mesh = "z siatką"
            elif substrate == "podłoże drewniane (parkiet, deska)":
                st.info("ℹ️ Wylewanie masy na podłożu drewnianym wymaga uzbrojenia siatką AR 150 zaszpachlowaną masą szpachlową z plastyfikatorem.")
                leveling_mesh = "z siatką"
            else:
                leveling_mesh = st.radio("Rodzaj wyrównania:", ["bez siatki", "z siatką"], index=0, horizontal=True, key=f"lev_mesh_demo_{active_id}")
            has_adhesive_residues = st.radio("Czy na podłożu są pozostałości starych spoin klejowych?", ["TAK", "NIE"], index=1, horizontal=True, key=f"adhesive_res_{active_id}") == "TAK"
        elif h_type == "bruzdowane" and bruzdowane_wybor == "masa samorozlewna":
            st.info("Wyrównanie jest wymuszone przez technologię 'masa samorozlewna' na ogrzewaniu bruzdowanym.")
            needs_levelling = "TAK"
            leveling_thickness = 5
            st.info("Grubość masy została automatycznie ustalona na 5 mm.")
            if substrate == "suchy jastrych (knauf, fermacell itp.)":
                leveling_mesh = "z siatką"
        elif h_type == "elektryczne (powierzchniowe)":
            st.info("Wzór przygotowania podłoża pod ogrzewanie elektryczne powierzchniowe jest określony jednoznacznie (dwukrotne szpachlowanie masą szpachlową z plastyfikatorem + wylanie masy 5 mm).")
            needs_levelling = "TAK"
            leveling_thickness = 5
            st.info("Grubość masy została automatycznie ustalona na 5 mm.")
            if substrate == "suchy jastrych (knauf, fermacell itp.)":
                leveling_mesh = "z siatką"
        elif substrate == "masa samorozlewna":
            if "needs_lev_radio" in st.session_state.get("highlight_fields", set()):
                st.markdown("<span style='color:red; font-weight:bold;'>4a. Czy całość podłoża wymaga wyrównania masą samorozlewną?</span>", unsafe_allow_html=True)
                needs_lbl = ":red[Wyrównanie masą:]"
            else:
                st.write("4a. Czy całość podłoża wymaga wyrównania masą samorozlewną?")
                needs_lbl = "Wyrównanie masą:"
            col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
            with col_radio:
                _kotwica("needs_lev_radio")
                needs_levelling = st.radio(needs_lbl, ["TAK", "NIE"], index=1, horizontal=True, key=f"needs_lev_radio_{active_id}")
            with col_bulb:
                info_bulb(
                    key="needs_lev_bulb_1",
                    title="Wylewanie masy samorozlewnej",
                    description="**Wylanie masy samorozlewnej** (czy inaczej wyrównującej) stosujemy w celu zniwelowania nierówności i wygładzenia powierzchni.",
                    image_path=["wylanie_masy_1.jpg", "wylanie_masy_2.jpg"]
                )
            already_levelled = "NIE"
            leveling_thickness = 0
            leveling_mesh = "bez siatki"
            if needs_levelling == "TAK":
                _kotwica("lev_thick_other")
                leveling_thickness = st.number_input("Planowana grubość masy (mm):", min_value=0, value=None, key=f"lev_thick_other_{active_id}")
                st_val = st.session_state.get(f'strength_val_slider_{active_id}', 3)
                if st_val == 2:
                    st.info("ℹ️ Wyrównanie słabej masy samopoziomującej wymaga uzbrojenia siatką AR 150.")
                    leveling_mesh = "z siatką"
                else:
                    leveling_mesh = st.radio("Rodzaj wyrównania:", ["bez siatki", "z siatką"], index=0, horizontal=True, key=f"lev_mesh_other_{active_id}")
        elif substrate == "suchy jastrych (knauf, fermacell itp.)":
            if flooring_type in ["lvt cienkie", "pcv w rolce", "wykładzina dywanowa"]:
                st.warning("⚠️ **Uwaga:** Przy montażu cienkich okładzin (LVT cienkie, PCV w rolce, wykładzina dywanowa) na suchym jastrychu istnieje ryzyko optycznego odznaczania się (kopiowania) łączeń płyt na gotowej podłodze. Aby temu zapobiec, zaleca się pełne wyrównanie podłoża masą samorozlewną lub co najmniej zaszpachlowanie łączeń płyt.")
            st.write("4a. Czy podłoże wymaga wylania masy?")
            col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
            with col_radio:
                needs_levelling = st.radio("Wylanie masy:", ["TAK", "NIE"], index=1, horizontal=True, key=f"dry_res_lev_{active_id}")
            with col_bulb:
                info_bulb(
                    key="needs_lev_bulb_2",
                    title="Wylewanie masy samorozlewnej",
                    description="**Wylanie masy samorozlewnej** (czy inaczej wyrównującej) stosujemy w celu zniwelowania nierówności i wygładzenia powierzchni.",
                    image_path=["wylanie_masy_1.jpg", "wylanie_masy_2.jpg"]
                )
            szpachlowanie_laczen = "NIE"
            already_levelled = "NIE"
            leveling_thickness = 0
            leveling_mesh = "bez siatki"
            if needs_levelling == "TAK":
                _kotwica("dry_res_thick")
                leveling_thickness = st.number_input("Planowana grubość masy (mm):", min_value=0, value=None, key=f"dry_res_thick_{active_id}")
                leveling_mesh = "z siatką"
                st.info("ℹ️ Wylewanie masy na suchym jastrychu wymaga uzbrojenia siatką AR 150 zaszpachlowaną masą szpachlową z plastyfikatorem.")
            else:
                st.write("Czy podłoże wymaga szpachlowania łączeń?")
                szpachlowanie_laczen = st.radio("Szpachlowanie łączeń:", ["TAK", "NIE"], index=1, horizontal=True, key=f"dry_res_szpachl_{active_id}")
        elif flooring_type == "lvt cienkie" and substrate != "masa samorozlewna":
            st.write("4a. Czy podłoże zostało wyrównane masą samorozlewną?")
            _kotwica("lvt_already_lev")
            lvt_already = st.radio("Wyrównanie:", ["TAK", "NIE"], index=1, horizontal=True, key=f"lvt_already_lev_{active_id}")
            if lvt_already == "TAK":
                already_levelled = "TAK"
                needs_levelling = "NIE"
            else:
                already_levelled = "NIE"
                needs_levelling = "TAK"
                st.info("Wyrównanie podłoża (masą WAKOL Z 675) jest technologicznie wymuszone pod okładzinę LVT cienkie.")
                _kotwica("lvt_lev_thick")
                leveling_thickness = st.number_input("Planowana grubość masy (mm):", min_value=0, value=None, key=f"lvt_lev_thick_{active_id}")
                if substrate == "suchy jastrych (knauf, fermacell itp.)":
                    st.info("ℹ️ Wylewanie masy na suchym jastrychu wymaga uzbrojenia siatką AR 150 zaszpachlowaną masą szpachlową z plastyfikatorem.")
                    leveling_mesh = "z siatką"
                elif substrate == "podłoże drewniane (parkiet, deska)":
                    st.info("ℹ️ Wylewanie masy na podłożu drewnianym wymaga uzbrojenia siatką AR 150 zaszpachlowaną masą szpachlową z plastyfikatorem.")
                    leveling_mesh = "z siatką"
                else:
                    leveling_mesh = st.radio("Rodzaj wyrównania:", ["bez siatki", "z siatką"], index=0, horizontal=True, key=f"lvt_lev_mesh_{active_id}")
        else:
            if "needs_lev_radio" in st.session_state.get("highlight_fields", set()):
                st.markdown("<span style='color:red; font-weight:bold;'>4a. Czy całość podłoża wymaga wyrównania masą samorozlewną?</span>", unsafe_allow_html=True)
                needs_lbl = ":red[Wyrównanie masą:]"
            else:
                st.write("4a. Czy całość podłoża wymaga wyrównania masą samorozlewną?")
                needs_lbl = "Wyrównanie masą:"
            col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
            with col_radio:
                _kotwica("needs_lev_radio")
                needs_levelling = st.radio(needs_lbl, ["TAK", "NIE"], index=1, horizontal=True, key=f"needs_lev_radio_{active_id}")
            with col_bulb:
                info_bulb(
                    key="needs_lev_bulb_3",
                    title="Wylewanie masy samorozlewnej",
                    description="**Wylanie masy samorozlewnej** (czy inaczej wyrównującej) stosujemy w celu zniwelowania nierówności i wygładzenia powierzchni.",
                    image_path=["wylanie_masy_1.jpg", "wylanie_masy_2.jpg"]
                )
            if needs_levelling == "TAK":
                _kotwica("lev_thick_other")
                leveling_thickness = st.number_input("Planowana grubość masy (mm):", min_value=0, value=None, key=f"lev_thick_other_{active_id}")
                if substrate == "suchy jastrych (knauf, fermacell itp.)":
                    st.info("ℹ️ Wylewanie masy na suchym jastrychu wymaga uzbrojenia siatką AR 150 zaszpachlowaną masą szpachlową z plastyfikatorem.")
                    leveling_mesh = "z siatką"
                elif substrate == "podłoże drewniane (parkiet, deska)":
                    st.info("ℹ️ Wylewanie masy na podłożu drewnianym wymaga uzbrojenia siatką AR 150 zaszpachlowaną masą szpachlową z plastyfikatorem.")
                    leveling_mesh = "z siatką"
                else:
                    leveling_mesh = st.radio("Rodzaj wyrównania:", ["bez siatki", "z siatką"], index=0, horizontal=True, key=f"lev_mesh_other_{active_id}")
            elif flooring_type in ["wykładzina dywanowa", "pcv w rolce"]:
                st.warning("Pod wybraną okładzinę wymagane jest wyrównanie podłoża.")
                if "already_lev_radio" in st.session_state.get("highlight_fields", set()):
                    st.markdown("<span style='color:red; font-weight:bold;'>Czy podłoże zostało wyrównane masą samorozlewną?</span>", unsafe_allow_html=True)
                    already_lbl = ":red[Wcześniejsze wyrównanie:]"
                else:
                    st.write("Czy podłoże zostało wyrównane masą samorozlewną?")
                    already_lbl = "Wcześniejsze wyrównanie:"
                _kotwica("already_lev_radio")
                already_levelled = st.radio(already_lbl, ["TAK", "NIE"], index=1, horizontal=True, key=f"already_lev_radio_{active_id}")

        if already_levelled == "TAK":
            moisture_lbl = "Ocena wilgotności masy samorozlewnej:"
            if "already_lev_moisture" in st.session_state.get("highlight_fields", set()):
                moisture_lbl = f":red[{moisture_lbl}]"
            _kotwica("already_lev_moisture")
            moisture = st.radio(moisture_lbl, ["suche", "ponadnormatywnie wilgotne"], index=None, horizontal=True, key=f"already_lev_moisture_{active_id}")

        st.divider()

        # 3. Whole RP, Whole fleece & Local fleece (4aa., 4b., 4c.)
        whole_rp = "NIE"
        whole_fleece = "NIE"
        local_fleece = "NIE"
        local_fleece_m2 = 0.0
        local_fleece_reason = ""
        cork_rubber_mat = "NIE"

        if needs_levelling == "TAK" and substrate == "suchy jastrych (knauf, fermacell itp.)":
            st.info("ℹ️ Wylewanie masy samopoziomującej na suchym jastrychu (z siatką AR 150) wyklucza konieczność stosowania płyt odsprzęgających RP oraz maty flizelinowej.")
        elif needs_levelling == "TAK":
            st.write("4aa. Czy całość podłoża wymaga uzbrojenia płytą RP?")
            _kotwica("whole_rp")
            whole_rp = st.radio("Uzbrojenie płytą RP na całej powierzchni:", ["TAK", "NIE"], index=1, horizontal=True, key=f"whole_rp_{active_id}")
            if whole_rp == "TAK":
                st.info("ℹ️ Zgodnie z wytycznymi technologicznymi, wylewanie masy samorozlewnej nastąpi na uprzednio przyklejoną płytę RP, bezpośrednio, bez konieczności stosowania gruntu.")
        elif substrate == "suchy jastrych (knauf, fermacell itp.)":
            if flooring_type == "deska lita":
                st.info("ℹ️ Układanie deski litej na suchym jastrychu wymaga uzbrojenia płytą RP na całej powierzchni. Opcja została ustawiona automatycznie.")
                whole_rp = "TAK"
                whole_fleece = "NIE"
            elif flooring_type == "lity parkiet":
                if parkiet_pattern == "na dziko (okrętowy / dziki)":
                    st.info("ℹ️ Zgodnie z wytycznymi WAKOL, montaż parkietu litego wzór na dziko na suchym jastrychu wymaga uzbrojenia płytą RP 104 na całej powierzchni. Opcja została ustawiona automatycznie.")
                    whole_rp = "TAK"
                    whole_fleece = "NIE"
                else:
                    st.info("ℹ️ Zgodnie z wytycznymi WAKOL, montaż parkietu litego na suchym jastrychu (Fermacell / Knauf / Lindner) wymaga zastosowania maty flizelinowej WAKOL EM 140 na całej powierzchni. Opcja została ustawiona automatycznie.")
                    whole_fleece = "TAK"
                    whole_rp = "NIE"
            else:
                st.write("4aa. Czy całość podłoża wymaga uzbrojenia płytą RP?")
                _kotwica("whole_rp")
                whole_rp = st.radio("Uzbrojenie płytą RP na całej powierzchni:", ["TAK", "NIE"], index=1, horizontal=True, key=f"whole_rp_{active_id}")
                if whole_rp == "TAK":
                    whole_fleece = "NIE"
                else:
                    st.write("4b. Czy całość podłoża wymaga uzbrojenia matą flizelinową?")
                    _kotwica("whole_fl")
                    whole_fleece = st.radio("Uzbrojenie flizeliną na całej powierzchni:", ["TAK", "NIE"], index=1, horizontal=True, key=f"whole_fl_{active_id}")

            cork_rubber_mat = "NIE"
            local_fleece = "NIE"
            local_fleece_m2 = 0.0
            local_fleece_reason = ""
        else:
            temp_strength_val = st.session_state.get(f"strength_val_slider_{active_id}", 3)
            is_weak_mass = (substrate == "masa samorozlewna" or already_levelled == "TAK") and temp_strength_val in [1, 2] and needs_levelling == "NIE"
            
            lam_c20 = flooring_type == "podłoga laminowana" and (substrate == "masa samorozlewna" or already_levelled == "TAK") and needs_levelling == "NIE" and temp_strength_val == 3
            if (substrate == "masa samorozlewna" or already_levelled == "TAK") and needs_levelling == "NIE" and temp_strength_val >= 3 and not lam_c20:
                st.info("ℹ️ **Brak konieczności uzbrojenia:** Wytrzymałość masy jest odpowiednia (klasa C20 lub wyższa). Podłoże nie wymaga stosowania płyt odsprzęgających RP ani maty flizelinowej.")
                whole_rp = "NIE"
                whole_fleece = "NIE"
                cork_rubber_mat = "NIE"
                local_fleece = "NIE"
                local_fleece_m2 = 0.0
                local_fleece_reason = ""
            else:
                temp_whole_rp_val = st.session_state.get(f"whole_rp_{active_id}", "NIE")
                temp_whole_fl_val = st.session_state.get(f"whole_fl_{active_id}", "NIE")
                if lam_c20 and temp_whole_rp_val != "TAK" and temp_whole_fl_val != "TAK":
                    st.error("🚨 **WYMAGANA AKCJA:** Laminatu nie można kleić bezpośrednio na masie C20. Klejenie jest możliwe po uzbrojeniu podłoża: zaznacz **TAK** przy macie flizelinowej (4b) lub płycie RP (4aa) poniżej. W przeciwnym razie – montaż na pływająco.")
                if is_weak_mass and temp_whole_rp_val != "TAK" and temp_whole_fl_val != "TAK":
                    st.error("🚨 **WYMAGANA AKCJA:** Podłoże ze słabej/bardzo słabej masy samorozlewnej (poniżej C20) wymaga uzbrojenia. Zaznacz **TAK** przy uzbrojeniu płytą RP (4aa) lub matą flizelinową (4b) poniżej!")

                st.write("4aa. Czy całość podłoża wymaga uzbrojenia płytą RP?")
                default_rp_index = 0 if (flooring_type == "deska lita" and temp_strength_val <= 2) else 1
                _kotwica("whole_rp")
                whole_rp = st.radio("Uzbrojenie płytą RP na całej powierzchni:", ["TAK", "NIE"], index=default_rp_index, horizontal=True, key=f"whole_rp_{active_id}")

                st.write("4b. Czy całość podłoża wymaga uzbrojenia matą flizelinową?")
                _kotwica("whole_fl")
                whole_fleece = st.radio("Uzbrojenie flizeliną na całej powierzchni:", ["TAK", "NIE"], index=1, horizontal=True, key=f"whole_fl_{active_id}")

                st.write("4bb. Czy całość podłoża wymaga zastosowania maty gumowo-korkowej?")
                cork_rubber_mat = st.radio("Zastosowanie maty gumowo-korkowej na całej powierzchni:", ["TAK", "NIE"], index=1, horizontal=True, key=f"cork_rubber_mat_{active_id}")

                local_fleece = "NIE"
                local_fleece_m2 = 0.0
                local_fleece_reason = ""
                if whole_fleece == "NIE":
                    st.write("4c. Czy wymagane jest miejscowe uzbrojenie podłoża matą flizelinową?")
                    col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
                    with col_radio:
                        local_fleece = st.radio("Miejscowe uzbrojenie flizeliną:", ["TAK", "NIE"], index=1, horizontal=True, key=f"local_fl_{active_id}")
                with col_bulb:
                    info_bulb(
                        key="local_fleece_bulb",
                        title="Miejscowe uzbrojenie matą flizelinową",
                        description="**Miejscowe uzbrojenie matą flizelinową** stosujemy na fragmenty podłoża, które są stabilne, ale noszą znamiona uszkodzeń, w konsekwencji czego mogą być potencjalnie miejscami, gdzie okładzina odspoi się od podłoża.",
                        image_path=["uzbrojenie_flizelinowe_1.jpg", "uzbrojenie_flizelinowe_2.jpg"]
                    )
                if local_fleece == "TAK":
                    col_lf1, col_lf2 = st.columns(2)
                    with col_lf1:
                        local_fleece_m2 = st.number_input("Powierzchnia uzbrojenia (m²):", min_value=0.0, step=0.1, value=None, key=f"lf_m2_{active_id}")
                    with col_lf2:
                        local_fleece_reason = st.text_input("Przyczyna / cel uzbrojenia:", value="", key=f"lf_reason_{active_id}")

            st.divider()

        # 4. Holes (4d.)
        hole_details = ""
        holes_depth = None
        h_depth = None; h_width = None; h_length = None
        img_holes = []
        holes_use_plasticizer = "NIE"
        if _force_holes:
            holes = "TAK"
            st.info("ℹ️ Ubytki po skuciu płytek ceramicznych — podaj wymiary:")
            col_h1, col_h2, col_h3 = st.columns(3)
            with col_h1: h_depth = st.number_input("Głębokość ubytków (cm)", min_value=0.0, value=None, key=f"h_depth_f_{active_id}")
            with col_h2: h_width = st.number_input("Szerokość ubytków (cm)", min_value=0.0, value=None, key=f"h_width_f_{active_id}")
            with col_h3: h_length = st.number_input("Długość ubytków (m)", min_value=0.0, value=None, key=f"h_length_f_{active_id}")
            if h_depth and h_width and h_length: hole_details = f" o wymiarach ok. {h_length} m x {h_width} cm i głębokości {h_depth} cm"
            holes_depth = h_depth
            img_holes = st.file_uploader("Zdjęcia ubytków po skuciu:", accept_multiple_files=True, type=["png", "jpg", "jpeg"], key=f"img_holes_f_{active_id}")
        elif substrate == "suchy jastrych (knauf, fermacell itp.)":
            holes = "NIE"
        else:
            st.write("4d. Czy są ubytki bądź zdegradowane fragmenty wymagające wypełnienia masą naprawczą?")
            col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
            with col_radio:
                holes = st.radio("Ubytki:", ["TAK", "NIE"], index=1, horizontal=True, key=f"holes_radio_{active_id}")
            with col_bulb:
                info_bulb(
                    key="holes_bulb",
                    title="Wypełnianie ubytków masą naprawczą",
                    description="**Wypełnienie ubytków i zdegradowanych fragmentów** masą naprawczą stosujemy w celu przywrócenia ciągłości, stabilności i nośności jastrychu w miejscach głębokich wykruszeń, uszkodzeń czy po bruzdach instalacyjnych.",
                    image_path=["ubytki_masa_naprawcza_1.jpg", "ubytki_masa_naprawcza_2.jpg"]
                )
            col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
            with col_radio:
                holes_use_plasticizer = st.radio("Czy konieczne jest użycie plastyfikatora?", ["TAK", "NIE"], index=1, horizontal=True, key=f"holes_plast_{active_id}")
            with col_bulb:
                info_bulb(
                    key="holes_plast_bulb",
                    title="Kiedy używamy plastyfikatora?",
                    description="Plastyfikator dodany do masy znacząco poprawia jej parametry wytrzymałościowe. Uplastycznia masę i zwiększa przyczepność masy do różnych powierzchni.\n\n**Kiedy używamy plastyfikatora?**\n* kiedy rozciągamy masę do bardzo niskich grubości,\n* kiedy szpachlujemy powierzchnie charakteryzujące się słabą przyczepnością, jak plastik, metal, ceramika itp.,\n* kiedy uzupełniamy masą wypełnienia, w których znajdują się elastyczne przewody, peszle, rurki,\n* kiedy chcemy jednocześnie wzmocnić szpachlowany fragment.",
                    image_path=None
                )
            if holes == "TAK":
                col_h1, col_h2, col_h3 = st.columns(3)
                with col_h1: h_depth = st.number_input("Głębokość (cm)", min_value=0.0, value=None, key=f"input_h_depth_{active_id}")
                with col_h2: h_width = st.number_input("Szerokość (cm)", min_value=0.0, value=None, key=f"input_h_width_{active_id}")
                with col_h3: h_length = st.number_input("Długość (m)", min_value=0.0, value=None, key=f"input_h_length_{active_id}")
                if h_depth and h_width and h_length: hole_details = f" o wymiarach ok. {h_length} m x {h_width} cm i głębokości {h_depth} cm"
                holes_depth = h_depth
                img_holes = st.file_uploader("Zdjęcia ubytków:", accept_multiple_files=True, type=["png", "jpg", "jpeg"], key=f"img_holes_{active_id}")

        st.divider()

        # 5. Pęknięcia podłoża
        cracks_pek = "NIE"
        pek_meters = 0.0
        img_pek = []
        if substrate != "suchy jastrych (knauf, fermacell itp.)":
            st.write("5. Czy występują pęknięcia podłoża wymagające zespolenia?")
            col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
            with col_radio:
                cracks_pek = st.radio("Pęknięcia do zespolenia:", ["TAK", "NIE"], index=1, horizontal=True, key=f"input_cracks_pek_{active_id}")
            with col_bulb:
                info_bulb(
                    key="cracks_pek_bulb",
                    title="Pęknięcia podłoża do zespolenia",
                    description="**Pęknięcia** przechodzące przez całą grubość jastrychu – szczególnie te, które klawiszują (uginają się pod obciążeniem) lub mogą się powiększać – wymagają **zespolenia siłowego**.",
                    image_path=["dylatacje_klawiszujace_3.png", "dylatacje_klawiszujace_4.png"]
                )
            if cracks_pek == "TAK":
                pek_meters = st.number_input("Długość pęknięć do zespolenia (mb):", min_value=0.0, step=0.1, value=None, key=f"input_pek_meters_{active_id}")
                img_pek = st.file_uploader("Zdjęcia pęknięć:", accept_multiple_files=True, type=["png", "jpg", "jpeg"], key=f"img_pek_{active_id}")

            st.divider()

        # 6. Klawiszujące dylatacje pozorne / elementy do ustabilizowania
        stabilize_elements = "NIE"
        cracks_klaw = "NIE"
        klaw_meters = 0.0
        img_klaw = []
        if substrate == "suchy jastrych (knauf, fermacell itp.)":
            st.write("6. Czy występują elementy wymagające ustabilizowania?")
            stabilize_elements = st.radio("Elementy wymagające ustabilizowania:", ["TAK", "NIE"], index=1, horizontal=True, key=f"dry_stabilize_{active_id}")
        else:
            st.write("6. Czy występują klawiszujące dylatacje pozorne?")
            col_radio, col_bulb = st.columns([12, 1], vertical_alignment="bottom")
            with col_radio:
                cracks_klaw = st.radio("Klawiszowanie pozorne:", ["TAK", "NIE"], index=1, horizontal=True, key=f"input_cracks_klaw_{active_id}")
            with col_bulb:
                info_bulb(
                    key="cracks_klaw_bulb",
                    title="Klawiszujące dylatacje pozorne",
                    description="**Dylatacje pozorne** – inaczej zwane dylatacjami technicznymi, dzielącymi pomieszczenia.\n\nW przypadku gdy klawiszują – to znaczy, że jedna powierzchnia względem drugiej ulega ugięciu w momencie jej obciążania, np. podczas chodzenia. Wówczas wymagają **zespolenia siłowego żywicą**.",
                    image_path=["dylatacje_klawiszujace_1.png", "dylatacje_klawiszujace_2.png"]
                )
            if cracks_klaw == "TAK":
                klaw_meters = st.number_input("Długość klawiszujących dylatacji (mb):", min_value=0.0, step=0.1, value=None, key=f"input_klaw_meters_{active_id}")
                img_klaw = st.file_uploader("Zdjęcia klawiszujących dylatacji:", accept_multiple_files=True, type=["png", "jpg", "jpeg"], key=f"img_klaw_{active_id}")

        st.divider()
        st.write("7. Czy dylatacje obwodowe zostały zachowane prawidłowo?")
        dilatations_obw_ok = st.radio("Dylatacje obwodowe:", ["TAK", "NIE"], index=0, horizontal=True, key=f"input_dilatations_obw_ok_{active_id}")

    col_w1, col_w2 = st.columns(2)
    with col_w1: temp_air = st.number_input("8. Temperatura powietrza (°C)", step=0.5, value=None, key="input_temp_air")
    with col_w2: hum_air = st.number_input("9. Wilgotność powietrza (%)", step=1.0, value=None, key="input_hum_air")

    st.write("10. Rodzaj wentylacji")
    ventilation_type = st.radio("Wentylacja:", ["Grawitacyjna", "Mechaniczna"], index=None, horizontal=True, key=f"input_ventilation_type_{active_id}")

    dodatkowe_czynnosci = st.session_state.get(f"input_dodatkowe_czynnosci_{active_id}", "") or ""
    dodatkowe_informacje = st.text_area("Dodatkowe informacje z oględzin (opcjonalnie):", placeholder="Wpisz inne zaobserwowane uwagi do protokołu...", key=f"input_dodatkowe_informacje_{active_id}")
    img_dodatkowe = st.file_uploader("Zdjęcia:", accept_multiple_files=True, type=["png", "jpg", "jpeg"], key=f"img_dod_{active_id}")

    if substrate not in ["suchy jastrych (knauf, fermacell itp.)", "podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB"]:
        st.write("### 11. Testy mechaniczne i Wytrzymałość")
        col_t1, col_t2, col_t3 = st.columns(3)
        with col_t1: test_hammer = st.selectbox("Młotek", ["", "negatywny", "dostateczny", "pozytywny"], index=0, key=f"input_test_hammer_{active_id}")
        with col_t2: test_ripper = st.selectbox("Rysik", ["", "negatywny", "dostateczny", "pozytywny"], index=0, key=f"input_test_ripper_{active_id}")
        with col_t3: test_brush = st.selectbox("Szczotka", ["", "negatywny", "dostateczny", "pozytywny"], index=0, key=f"input_test_brush_{active_id}")
        img_mech = st.file_uploader("Zdjęcia z testów mechanicznych:", accept_multiple_files=True, type=["png", "jpg", "jpeg"], key=f"img_mech_{active_id}")
        st.write("**Badanie PressoMess**")
        presso_results = []
        # Na start 2 próby; kolejne (do 6) dodaje się przyciskiem – mniej miejsca na telefonie
        _presso_klucz = f"presso_liczba_{active_id}"
        _presso_wypelnione = max([i + 1 for i in range(6) if st.session_state.get(f"p_{i}_{active_id}") is not None] or [0])
        _presso_n = min(6, max(2, st.session_state.get(_presso_klucz, 2), _presso_wypelnione))
        st.session_state[_presso_klucz] = _presso_n
        for i in range(_presso_n):
            if i % 3 == 0:
                _presso_cols = st.columns(3)  # nowy wiersz co 3 próby – na telefonie kolejność 1, 2, 3…
            with _presso_cols[i % 3]:
                presso_results.append(st.number_input(f"Próba {i+1} (N/mm²)", min_value=0.0, step=0.1, format="%.2f", key=f"p_{i}_{active_id}", value=None))
        presso_results += [None] * (6 - _presso_n)
        if _presso_n < 6:
            def _dodaj_probe(klucz=_presso_klucz):
                st.session_state[klucz] = min(6, st.session_state.get(klucz, 2) + 1)
            st.button("➕ Dodaj kolejną próbę", key=f"presso_dodaj_{active_id}", on_click=_dodaj_probe)
        img_presso = st.file_uploader("Zdjęcia - PressoMess:", accept_multiple_files=True, type=["png", "jpg", "jpeg"], key=f"img_presso_{active_id}")
    else:
        test_hammer = ""
        test_ripper = ""
        test_brush = ""
        presso_results = []
    
    col_str_label, col_str_bulb = st.columns([4, 1], vertical_alignment="center")
    with col_str_label:
        st.markdown("<h3 style='margin: 0; font-weight: bold;'>Ocena ogólna wytrzymałości podłoża</h3>", unsafe_allow_html=True)
    with col_str_bulb:
        info_bulb(
            key="strength_test_bulb",
            title="Badanie wytrzymałości podłoża testem rysika",
            description="**Podstawowym testem wytrzymałości podkładu jest test rysika.** Na podstawie tego badania jesteśmy w stanie odpowiednio skategoryzować jakość podkładu.",
            image_path=[
                "badanie_rysikiem_mocny.jpg",
                "badanie_rysikiem_umiarkowanie_mocny.jpg",
                "badanie_rysikiem_umiarkowanie_slaby.jpg",
                "badanie_rysikiem_slaby.jpg",
                "badanie_rysikiem_bardzo_slaby.jpg"
            ],
            tab_names=["Mocny", "Umiarkowanie mocny", "Umiarkowanie słaby", "Słaby", "Bardzo słaby"]
        )

    strength_labels = {1: "bardzo słaby", 2: "słaby", 3: "umiarkowanie słaby", 4: "umiarkowanie mocny", 5: "mocny"}

    # Podłoże już wyrównane masą: oceniamy wytrzymałość MASY (suwak), także na drewnie / OSB / płytkach
    _mass_on_top = (already_levelled == "TAK")
    if _mass_on_top and substrate in ["podłoże z płyty OSB", "podłoże drewniane (parkiet, deska)", "płytki ceramiczne"]:
        st.caption("Podłoże zostało wyrównane masą – oceń wytrzymałość masy samorozlewnej.")
    if substrate == "podłoże z płyty OSB" and not _mass_on_top:
        strength_val = 5
        st.info("Ocena ogólna wytrzymałości podłoża: **mocny** — wartość ustawiona automatycznie dla płyty OSB.")
    elif substrate == "suchy jastrych (knauf, fermacell itp.)":
        strength_val = 4
        st.info("Ocena ogólna wytrzymałości podłoża: **umiarkowanie mocny** — wartość ustawiona automatycznie dla suchego jastrychu.")
    elif substrate == "podłoże drewniane (parkiet, deska)" and not _mass_on_top:
        strength_val = 4
        st.info("Ocena ogólna wytrzymałości podłoża: **umiarkowanie mocny** — wartość ustawiona automatycznie dla podłoża drewnianego.")
    elif substrate == "płytki ceramiczne" and not _mass_on_top:
        strength_val = 4
        st.info("Ocena ogólna wytrzymałości podłoża: **umiarkowanie mocny** — wartość ustawiona automatycznie dla płytek ceramicznych.")
    else:
        default_strength = st.session_state.get(f"strength_val_slider_{active_id}", 3)
        _kotwica("strength_val_slider")
        strength_val = st.select_slider("", options=[1, 2, 3, 4, 5], value=default_strength, format_func=lambda x: strength_labels[x], key=f"strength_val_slider_{active_id}")
        if substrate == "masa samorozlewna" or already_levelled == "TAK":
            strength_c_map = {
                1: "poniżej C20",
                2: "poniżej C20",
                3: "C20",
                4: "C25",
                5: "C30 i wyżej"
            }
            masa_class = strength_c_map.get(strength_val)
            if masa_class == "C20" and needs_levelling == "NIE":
                if flooring_type in ["lvt cienkie", "pcv w rolce", "wykładzina dywanowa"]:
                    st.info("ℹ️ Klasa wytrzymałości masy (C20) jest właściwa do zastosowania w użytku mieszkaniowym.")
                elif flooring_type == "deska warstwowa":
                    st.info("ℹ️ Klasa wytrzymałości masy (C20) pod tę okładzinę wymaga użycia kleju elastycznego.")

    # Dynamic check for mass strength requirements
    if (substrate == "masa samorozlewna" or already_levelled == "TAK") and strength_val == 1 and needs_levelling == "TAK":
        st.warning("⚠️ **Błąd technologiczny:** Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy.")

    if (already_levelled == "TAK" or substrate == "masa samorozlewna") and needs_levelling == "NIE":
        class_val = 0
        current_class = masa_class
        if current_class:
            if "poniżej" in current_class.lower() or "ponizej" in current_class.lower():
                class_val = 15
            elif any(w in current_class.lower() for w in ["powyżej", "powyzej", "wyżej", "wyzej"]):
                class_val = 35
            else:
                try:
                    class_val = int(current_class.replace("C", "").strip())
                except ValueError:
                    class_val = 0

            required_min = 25
            if flooring_type in ["deska lita", "lity parkiet", "mozaika drewniana"]:
                required_min = 30
            elif flooring_type in ["deska warstwowa", "podłoga laminowana", "lvt grube z twardym rdzeniem"]:
                required_min = 25
            elif flooring_type in ["lvt cienkie", "pcv w rolce", "wykładzina dywanowa"]:
                required_min = 20

            if class_val < 20:
                temp_whole_fl = st.session_state.get(f'whole_fl_{active_id}', "NIE")
                temp_whole_rp = st.session_state.get(f'whole_rp_{active_id}', "NIE")
                if temp_whole_fl != "TAK" and temp_whole_rp != "TAK":
                    st.warning("⚠️ **Błąd technologiczny:** Masa poniżej C20 stanowi nienormatywne podłoże do klejenia jakichkolwiek okładzin. Podłoże jest nienormatywnie słabe i wymaga wzmocnienia (zweryfikuj parametry wytrzymałości w sekcji \"11. Testy mechaniczne i Wytrzymałość\"). Istnieje możliwość uzbrojenia podłoża matą flizelinową WAKOL EM 140 lub płytą poliestrową/RP (👉 zaznacz w sekcji „🛠️ Dodatkowe czynności przygotowawcze”: punkt 4aa – płyta RP lub 4b – mata flizelinowa).")
            elif flooring_type in ["deska lita", "lity parkiet", "mozaika drewniana"] and class_val < 30:
                if klej_typ != "elastyczny":
                    st.warning(f"⚠️ **Błąd technologiczny:** Przy wytrzymałości masy {masa_class} konieczne jest użycie kleju elastycznego pod {flooring_type}. Zmień rodzaj kleju na górze strony.")
            elif flooring_type == "deska warstwowa" and class_val < 25:
                if klej_typ != "elastyczny":
                    st.warning(f"⚠️ **Błąd technologiczny:** Przy wytrzymałości masy {masa_class} konieczne jest użycie kleju elastycznego pod {flooring_type}. Zmień rodzaj kleju na górze strony.")
    if zakres_obszaru == "podział na sekcje":
        st.write("---")
        st.write("### 💾 Zapisz dane sekcji")
        col_save_btn, _ = st.columns([2, 2])
        with col_save_btn:
            if st.button("💾 Zapisz dane dla tego obszaru", use_container_width=True):
                if "saved_areas" not in st.session_state:
                    st.session_state.saved_areas = set()
                st.session_state.saved_areas.add(active_id)
                st.success(f"Zapisano dane dla obszaru: **{st.session_state.substrates[active_sub_idx]['area_name'] or f'Obszar {active_id + 1}'}**")

    st.write("### 13. Opcje raportu")
    include_cost = st.checkbox("Dołącz wstępny kosztorys materiałowy do protokołu (Netto)", value=True)

    # PAKOWANIE DANYCH DO SŁOWNIKA DLA FUNKCJI GENERUJĄCYCH
    dane_protokolu = {
        "include_cost": include_cost,
        "firma": firma,
        "flooring_type": flooring_type,
        "substrate": substrate,
        "masa_class": masa_class,
        "area_m2": area_m2,
        "klej_typ": klej_typ,
        "lvt_bottom_type": lvt_bottom_type,
        "parkiet_pattern": parkiet_pattern,
        "substrate_age_val": substrate_age_val,
        "barrier_max": barrier_max,
        "heating_exists": heating_exists,
        "heating_info": heating_info,
        "heating_curing_done": heating_curing_done,
        "h_type": h_type,
        "bruzdowane_wybor": bruzdowane_wybor,
        "needs_levelling": needs_levelling,
        "leveling_thickness": leveling_thickness,
        "leveling_mesh": leveling_mesh,
        "already_levelled": already_levelled,
        "szpachlowanie_laczen": szpachlowanie_laczen,
        "requires_demolition": _force_levelling,
        "has_adhesive_residues": has_adhesive_residues,
        "local_leveling": local_leveling,
        "local_leveling_kg": local_leveling_kg,
        "local_leveling_details": local_leveling_details,
        "local_leveling_use_plasticizer": local_leveling_use_plasticizer,
        "whole_fleece": whole_fleece,
        "whole_rp": whole_rp,
        "local_fleece": local_fleece,
        "local_fleece_m2": local_fleece_m2,
        "local_fleece_reason": local_fleece_reason,
        "dilatations_obw_ok": dilatations_obw_ok,
        "cracks_klaw": cracks_klaw,
        "klaw_meters": klaw_meters,
        "cracks_pek": cracks_pek,
        "pek_meters": pek_meters,
        "stabilize_elements": stabilize_elements,
        "holes": holes,
        "holes_use_plasticizer": holes_use_plasticizer,
        "holes_depth": holes_depth if 'holes_depth' in locals() else None,
        "holes_width": h_width if 'h_width' in locals() else None,
        "holes_length": h_length if 'h_length' in locals() else None,
        "hole_details": hole_details,
        "ventilation_type": ventilation_type,
        "dodatkowe_informacje": dodatkowe_informacje,
        "moisture": moisture,
        "jastrych_moisture": jastrych_moisture if 'jastrych_moisture' in locals() else None,
        "podklad_moisture": podklad_moisture if 'podklad_moisture' in locals() else None,
        "emissions_test": emissions_test,
        "limit": limit,
        "curing_not_done": (heating_exists == "TAK" and heating_curing_done == "NIE"),
        "is_moisture_neg": is_moisture_high,
        "norm_val_bracket": f"({limit}% CM)" if substrate != "masa samorozlewna" else "(stan: sucha)",
        "decision_after_cure": decision_after_cure,
        "needs_drying_action": needs_drying_action,
        "test_hammer": test_hammer,
        "test_ripper": test_ripper,
        "test_brush": test_brush,
        "strength_labels": strength_labels,
        "strength_val": strength_val,
        "temp_air": temp_air,
        "hum_air": hum_air,
        "presso_results": presso_results,
        "images": {
            "Klawiszujące dylatacje": img_klaw if 'img_klaw' in locals() and img_klaw else [],
            "Pęknięcia podłoża": img_pek if 'img_pek' in locals() and img_pek else [],
            "Ubytki w podłożu": img_holes if 'img_holes' in locals() and img_holes else [],
            "Testy mechaniczne (rysik, młotek, szczotka)": img_mech if 'img_mech' in locals() and img_mech else [],
            "Badanie PressoMess": img_presso if 'img_presso' in locals() and img_presso else [],
            "Dodatkowe informacje z oględzin": img_dodatkowe if 'img_dodatkowe' in locals() and img_dodatkowe else []
        }
    }

    # --- GENEROWANIE PROTOKOŁU W ZALEŻNOŚCI OD WYBRANEJ OKŁADZINY ---
    validation_error_box = st.empty()
    if st.button(f"GENERUJ PROTOKÓŁ OGLĘDZIN DLA: {flooring_type.upper()}", type="primary", use_container_width=True):
        st.session_state["main_generated"] = True
    # Stary komunikat walidacji pokazujemy tylko, gdy nie trwa nowa próba generowania
    if st.session_state.get("validation_error_msg") and not st.session_state.get("main_generated", False):
        pokaz_blad_z_przewijaniem(validation_error_box, st.session_state.validation_error_msg, st.session_state.get("highlight_fields", set()))

    if st.session_state.get("main_generated", False):
        masa_error = ""
        temp_whole_fleece = st.session_state.get(f'whole_fl_{active_id}', "NIE")
        temp_whole_rp = st.session_state.get(f'whole_rp_{active_id}', "NIE")
        has_bypass = (temp_whole_fleece == "TAK" or temp_whole_rp == "TAK")

        if not has_bypass:
            if (substrate == "masa samorozlewna" or temp_already_levelled == "TAK") and temp_needs_levelling == "TAK" and strength_val == 1:
                masa_error = "⚠️ **Błąd technologiczny:** Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy (Zmień parametry w punkcie 4/4a (Wyrównanie masą) lub sekcji 11 - Testy mechaniczne i Wytrzymałość). Istnieje możliwość uzbrojenia podłoża matą flizelinową WAKOL EM 140 lub płytą poliestrową/RP (👉 zaznacz w sekcji „🛠️ Dodatkowe czynności przygotowawcze”: punkt 4aa – płyta RP lub 4b – mata flizelinowa)."
            
            if not masa_error and (substrate == "masa samorozlewna" or temp_already_levelled == "TAK") and masa_class and temp_needs_levelling == "NIE":
                if "poniżej" in masa_class.lower() or "ponizej" in masa_class.lower():
                    class_val = 15
                elif any(w in masa_class.lower() for w in ["powyżej", "powyzej", "wyżej", "wyzej"]):
                    class_val = 35
                else:
                    try:
                        class_val = int(masa_class.replace("C", "").strip())
                    except ValueError:
                        class_val = 0
                
                is_weak_mass_flizelina_case = (
                    (substrate == "masa samorozlewna" or temp_already_levelled == "TAK")
                    and strength_val in [1, 2]
                    and temp_needs_levelling == "NIE"
                    and flooring_type in ["deska warstwowa", "lity parkiet", "deska lita", "mozaika drewniana", "lvt grube z twardym rdzeniem"]
                )
                if is_weak_mass_flizelina_case:
                    if temp_whole_fleece != "TAK":
                        masa_error = "⚠️ **Błąd technologiczny:** Z uwagi na niską wytrzymałość masy samopoziomującej pod wybraną okładzinę, konieczne jest zastosowanie na całości maty flizelinowej WAKOL EM 140. 👉 Zaznacz 'TAK' w sekcji „🛠️ Dodatkowe czynności przygotowawcze”, punkt 4b."
                else:
                    if class_val < 20:
                        masa_error = "⚠️ **Błąd technologiczny:** Masa poniżej C20 stanowi nienormatywne podłoże do klejenia jakichkolwiek okładzin. Podłoże jest nienormatywnie słabe i wymaga wzmocnienia (zweryfikuj klasę wytrzymałości podłoża w sekcji 11 - Testy mechaniczne i Wytrzymałość). Istnieje możliwość uzbrojenia podłoża matą flizelinową WAKOL EM 140 lub płytą poliestrową/RP (👉 zaznacz w sekcji „🛠️ Dodatkowe czynności przygotowawcze”: punkt 4aa – płyta RP lub 4b – mata flizelinowa)."
                    elif flooring_type in ["deska lita", "lity parkiet", "mozaika drewniana"] and class_val < 30:
                        if klej_typ != "elastyczny":
                            masa_error = f"⚠️ **Błąd technologiczny:** Przy wytrzymałości masy {masa_class} konieczne jest użycie kleju elastycznego pod {flooring_type}. Zmień rodzaj kleju na górze strony."
                    elif flooring_type == "deska warstwowa" and class_val < 25:
                        if klej_typ != "elastyczny":
                            masa_error = f"⚠️ **Błąd technologiczny:** Przy wytrzymałości masy {masa_class} konieczne jest użycie kleju elastycznego pod {flooring_type}. Zmień rodzaj kleju na górze strony."

        # HELPER FUNCTIONS FOR MULTI-SUBSTRATE PROCESSING
        def get_dane_for_substrate(sub_idx):
            sub = st.session_state.substrates[sub_idx]
            sub_id = sub["id"]
            sub_name = st.session_state.get(f"area_name_{sub_id}", sub["area_name"])
            
            # Reading the keys from st.session_state with dynamic suffix
            sub_substrate = st.session_state.get(f"input_substrate_{sub_id}", sub["substrate_type"])

            # Podłoże niestabilne (demontaż / skucie całości) – obszar kończy się komunikatem
            demolition_kind = get_demolition_stop_kind(sub_substrate, st.session_state.get(f"substrate_stable_{sub_id}"), st.session_state.get(f"ceramic_action_{sub_id}"))
            if demolition_kind:
                return {"demolition_stop": demolition_kind, "substrate": sub_substrate, "area_name": sub_name, "id": sub_id,
                        "flooring_type": flooring_type, "materials": [], "images": {}}

            sub_area_m2 = st.session_state.get(f"input_area_m2_{sub_id}")
            sub_substrate_age_val = st.session_state.get(f"input_substrate_age_val_{sub_id}")
            stable = None
            sub_heating_exists = st.session_state.get(f"input_heating_exists_{sub_id}", "NIE")
            sub_h_type = st.session_state.get(f"input_h_type_{sub_id}", "wodne klasyczne")
            sub_bruzdowane_wybor = st.session_state.get(f"input_bruzdowane_wybor_{sub_id}", "masa samorozlewna") if (sub_heating_exists == "TAK" and sub_h_type == "bruzdowane") else None
            sub_heating_curing_done = st.session_state.get(f"input_heating_curing_done_{sub_id}", "NIE")
            
            sub_moisture_val = st.session_state.get(f"moisture_val_{sub_id}")
            sub_jastrych_moisture_val = st.session_state.get(f"jastrych_moisture_val_{sub_id}")
            sub_already_lev_moisture = st.session_state.get(f"already_lev_moisture_{sub_id}")
            sub_masa_moisture_radio = st.session_state.get(f"masa_moisture_radio_{sub_id}")
            sub_podklad_moisture_radio = st.session_state.get(f"podklad_moisture_radio_{sub_id}")
            sub_emissions_test_val = st.session_state.get(f"emissions_test_val_{sub_id}")
            
            # Norms & Moisture limits
            limit = 2.0
            barrier_max = 5.0
            _sub_substrate_no_moisture = False
            
            if sub_substrate == "płyta fundamentowa":
                limit = 1.5 if sub_heating_exists == "TAK" else 1.8
                barrier_max = 3.0 if sub_heating_exists == "TAK" else 5.0
            elif sub_substrate in ["jastrych cementowy", "strefy mokre"]:  # strefy mokre – normy jak jastrych cementowy
                limit = 1.5 if sub_heating_exists == "TAK" else 1.8
                barrier_max = 3.0 if sub_heating_exists == "TAK" else 5.0
            elif sub_substrate == "jastrych anhydrytowy":
                limit = 0.3 if sub_heating_exists == "TAK" else 0.5
                barrier_max = 0.0 # Anhydrite has no barrier option
            elif sub_substrate in ["podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "płytki ceramiczne", "suchy jastrych (knauf, fermacell itp.)"]:
                _sub_substrate_no_moisture = True
                limit = 0
                barrier_max = 0
            
            # Pre-resolve already_levelled state from session state
            temp_already_levelled = "NIE"
            if sub_substrate != "masa samorozlewna":
                if flooring_type == "lvt cienkie":
                    temp_already_levelled = st.session_state.get(f"lvt_already_lev_{sub_id}", "NIE")
                elif flooring_type in ["wykładzina dywanowa", "pcv w rolce"]:
                    needs_lev_val = st.session_state.get(f"needs_lev_radio_{sub_id}", "NIE")
                    if needs_lev_val == "NIE":
                        temp_already_levelled = st.session_state.get(f"already_lev_radio_{sub_id}", "NIE")
            
            # Resolve moisture, jastrych_moisture, podklad_moisture, emissions_test
            moisture = None
            jastrych_moisture = None
            podklad_moisture = None
            emissions_test = None
            
            if temp_already_levelled == "TAK":
                moisture = sub_already_lev_moisture
                if not _sub_substrate_no_moisture and sub_substrate != "masa samorozlewna":
                    jastrych_moisture = sub_jastrych_moisture_val
                    if sub_substrate == "płyta fundamentowa":
                        # Badanie emisyjności pod masą (pytanie 3a w ścieżce „podłoże już wyrównane”)
                        emissions_test = st.session_state.get(f"em_test_val_{sub_id}")
            elif sub_substrate == "masa samorozlewna":
                # Ocena masy w formularzu to tylko „sucha/mokra” – nie podstawiamy zmyślonych wartości CM
                moisture = sub_masa_moisture_radio if sub_masa_moisture_radio in ["sucha", "mokra"] else None
                podklad_moisture = sub_podklad_moisture_radio
            elif not _sub_substrate_no_moisture:
                moisture = sub_moisture_val
                if sub_substrate == "płyta fundamentowa":
                    emissions_test = sub_emissions_test_val
            
            # Resolve heating_info and heating_curing_done
            heating_info = ""
            heating_curing_done_val = None
            if sub_heating_exists == "TAK":
                mapping = {
                    "wodne klasyczne": "instalacja ogrzewania podłogowego wodna, klasyczna",
                    "bruzdowane": "instalacja ogrzewania podłogowego wodna, bruzdowana",
                    "w suchej zabudowie": "instalacja ogrzewania podłogowego wodna, w suchej zabudowie",
                    "elektryczne (powierzchniowe)": "instalacja ogrzewania podłogowego elektryczna, powierzchniowa",
                    "elektryczne (głębokie)": "instalacja ogrzewania podłogowego elektryczna, umieszczona głęboko w podłożu",
                    "płyta fundamentowa grzewcza": "ogrzewanie realizowane poprzez płytę fundamentową grzewczą"
                }
                heating_info = mapping.get(sub_h_type, sub_h_type)
                if sub_h_type not in ["bruzdowane", "elektryczne (powierzchniowe)"] and sub_substrate != "suchy jastrych (knauf, fermacell itp.)":
                    heating_curing_done_val = sub_heating_curing_done
                else:
                    heating_curing_done_val = "NIE DOTYCZY"
            else:
                heating_curing_done_val = "NIE DOTYCZY"
            
            is_moisture_high = False
            if not _sub_substrate_no_moisture and sub_substrate != "masa samorozlewna" and temp_already_levelled != "TAK":
                if moisture is not None and moisture > limit:
                    is_moisture_high = True
                # Płyta fundamentowa: negatywny wynik KRL = podwyższona wilgotność (bariera możliwa, jeśli spełnione pozostałe warunki)
                if sub_substrate == "płyta fundamentowa" and emissions_test == "negatywny":
                    is_moisture_high = True
            elif sub_substrate == "płyta fundamentowa" and temp_already_levelled != "TAK":
                if emissions_test == "negatywny" or (moisture is not None and moisture > limit):
                    is_moisture_high = True
            
            decision_after_cure = "Brak działań naprawczych (wilgoć w normie)"
            needs_drying_action = False
            
            if sub_substrate == "płyta fundamentowa" and temp_already_levelled != "TAK":
                # Płyta fundamentowa – bariera przeciwwilgociowa zawsze (sucha: z uwagi na funkcję i grubość płyty)
                too_wet = (moisture is not None and moisture > barrier_max)
                not_cured = (sub_heating_exists == "TAK" and heating_curing_done_val == "NIE")
                if too_wet or not_cured:
                    decision_after_cure = "osuszanie przed barierą"
                    needs_drying_action = True
                else:
                    decision_after_cure = "Wykonanie bariery przeciwwilgociowej"
            elif is_moisture_high:
                if sub_substrate == "jastrych anhydrytowy":
                    decision_after_cure = "Wyłącznie osuszanie jastrychu (brak możliwości wykonania bariery)"
                    needs_drying_action = True
                elif sub_substrate in ["jastrych cementowy", "płyta fundamentowa", "strefy mokre"]:
                    if sub_heating_exists == "TAK" and heating_curing_done_val != "NIE DOTYCZY":
                        if sub_h_type == "bruzdowane":
                            opt_dry = "zapewnienie podłożu odpowiednich warunków do schnięcia"
                        elif heating_curing_done_val == "NIE":
                            opt_dry = "Wyłącznie osuszanie jastrychu (brak możliwości wykonania bariery)"
                        else:
                            opt_dry = "przeprowadzenie kolejnego, krótkiego procesu wygrzewania"
                    else:
                        opt_dry = "dalsze osuszanie"

                    if sub_heating_exists == "TAK" and heating_curing_done_val == "NIE":
                        decision_after_cure = opt_dry
                        needs_drying_action = True
                    else:
                        exceeds = False
                        if moisture is not None and moisture > barrier_max:
                            exceeds = True
                        if exceeds:
                            decision_after_cure = opt_dry
                            needs_drying_action = True
                        else:
                            decision_after_cure = st.session_state.get(f"decision_radio_{sub_id}", "Wykonanie bariery przeciwwilgociowej")
                            needs_drying_action = (decision_after_cure != "Wykonanie bariery przeciwwilgociowej")
            
            # Leveling resolution
            _force_levelling = False
            _force_holes = False
            has_adhesive_residues = False
            
            if sub_substrate in ["podłoże drewniane (parkiet, deska)", "płytki ceramiczne"]:
                stable = st.session_state.get(f"substrate_stable_{sub_id}")
                # Drewno niestabilne i skucie całości płytek kończą się wcześniej (demolition_stop).
                # Tu zostaje tylko: płytki niestabilne -> skucie luźnych fragmentów i zaszpachlowanie ubytków.
                if stable == "NIE" and sub_substrate == "płytki ceramiczne":
                    _force_holes = True
            partial_tile_removal = _force_holes
            
            # Pre-resolve leveling variables
            temp_needs_levelling = "NIE"
            temp_leveling_thickness = 0
            temp_has_adhesive_residues = False
            
            lev_thick_demo = st.session_state.get(f"lev_thick_demo_{sub_id}")
            adhesive_res = st.session_state.get(f"adhesive_res_{sub_id}", "NIE")
            dry_res_lev = st.session_state.get(f"dry_res_lev_{sub_id}", "NIE")
            dry_res_thick = st.session_state.get(f"dry_res_thick_{sub_id}")
            needs_lev_radio = st.session_state.get(f"needs_lev_radio_{sub_id}", "NIE")
            lev_thick_other = st.session_state.get(f"lev_thick_other_{sub_id}")
            lvt_lev_thick = st.session_state.get(f"lvt_lev_thick_{sub_id}")
            
            if _force_levelling:
                temp_needs_levelling = "TAK"
                temp_leveling_thickness = lev_thick_demo
                temp_has_adhesive_residues = (adhesive_res == "TAK")
            elif sub_h_type == "bruzdowane" and sub_bruzdowane_wybor == "masa samorozlewna":
                temp_needs_levelling = "TAK"
                temp_leveling_thickness = 5
            elif sub_substrate == "suchy jastrych (knauf, fermacell itp.)":
                temp_needs_levelling = dry_res_lev
                if temp_needs_levelling == "TAK":
                    temp_leveling_thickness = dry_res_thick
            elif sub_substrate == "masa samorozlewna":
                temp_needs_levelling = needs_lev_radio
                if temp_needs_levelling == "TAK":
                    temp_leveling_thickness = lev_thick_other
            elif flooring_type == "lvt cienkie":
                lvt_already_val = st.session_state.get(f"lvt_already_lev_{sub_id}", "NIE")
                if lvt_already_val == "TAK":
                    temp_needs_levelling = "NIE"
                else:
                    temp_needs_levelling = "TAK"
                    temp_leveling_thickness = lvt_lev_thick
            else:
                temp_needs_levelling = needs_lev_radio
                if temp_needs_levelling == "TAK":
                    temp_leveling_thickness = lev_thick_other
            
            if temp_leveling_thickness is None:
                temp_leveling_thickness = 0
            
            local_lev = st.session_state.get(f"local_lev_{sub_id}", "NIE")
            ll_kg = st.session_state.get(f"ll_kg_{sub_id}")
            ll_plast = st.session_state.get(f"ll_plast_{sub_id}", "NIE")
            
            local_leveling = local_lev
            local_leveling_kg = ll_kg
            local_leveling_details = ""
            local_leveling_use_plasticizer = ll_plast
            
            if local_leveling == "TAK" and local_leveling_kg:
                bags_ll = math.ceil(local_leveling_kg / 25)
                local_leveling_details = f" (miejscowo wyrównano masą Z 645: {local_leveling_kg} kg, tj. {bags_ll} worków)"
            
            # leveling_mesh and leveling_thickness
            leveling_thickness = 0
            leveling_mesh = "bez siatki"
            already_levelled = "NIE"
            needs_levelling = temp_needs_levelling
            
            if sub_substrate != "masa samorozlewna":
                if flooring_type == "lvt cienkie":
                    already_levelled = st.session_state.get(f"lvt_already_lev_{sub_id}", "NIE")
                    if already_levelled == "NIE":
                        leveling_thickness = lvt_lev_thick
                        leveling_mesh = st.session_state.get(f"lvt_lev_mesh_{sub_id}", "bez siatki")
                        # Ogrzewanie bruzdowane (masa) / elektryczne powierzchniowe: formularz sam ustawia masę 5 mm
                        if sub_heating_exists == "TAK" and (sub_h_type == "elektryczne (powierzchniowe)" or (sub_h_type == "bruzdowane" and sub_bruzdowane_wybor == "masa samorozlewna")):
                            leveling_thickness = 5
                elif flooring_type in ["wykładzina dywanowa", "pcv w rolce"]:
                    needs_levelling = needs_lev_radio
                    if needs_levelling == "TAK":
                        leveling_thickness = lev_thick_other
                        leveling_mesh = st.session_state.get(f"lev_mesh_other_{sub_id}", "bez siatki")
                    else:
                        already_levelled = st.session_state.get(f"already_lev_radio_{sub_id}", "NIE")
                else:
                    needs_levelling = needs_lev_radio
                    if needs_levelling == "TAK":
                        leveling_thickness = lev_thick_other
                        leveling_mesh = st.session_state.get(f"lev_mesh_other_{sub_id}", "bez siatki")
            else:
                needs_levelling = needs_lev_radio
                if needs_levelling == "TAK":
                    leveling_thickness = lev_thick_other
                    leveling_mesh = st.session_state.get(f"lev_mesh_other_{sub_id}", "bez siatki")
            
            dry_res_szpachl = st.session_state.get(f"dry_res_szpachl_{sub_id}", "NIE")
            if sub_substrate == "suchy jastrych (knauf, fermacell itp.)":
                needs_levelling = dry_res_lev
                if needs_levelling == "TAK":
                    leveling_thickness = dry_res_thick
                    leveling_mesh = "z siatką"
                szpachlowanie_laczen = dry_res_szpachl
            else:
                szpachlowanie_laczen = "NIE"
                
            if sub_substrate == "podłoże drewniane (parkiet, deska)" and needs_levelling == "TAK":
                leveling_mesh = "z siatką"
            
            whole_fl = st.session_state.get(f"whole_fl_{sub_id}", "NIE")
            whole_rp = st.session_state.get(f"whole_rp_{sub_id}", "NIE")
            cork_rubber = st.session_state.get(f"cork_rubber_mat_{sub_id}", "NIE")
            local_fl = st.session_state.get(f"local_fl_{sub_id}", "NIE")
            lf_m2 = st.session_state.get(f"lf_m2_{sub_id}")
            lf_reason = st.session_state.get(f"lf_reason_{sub_id}", "")
            
            temp_strength = st.session_state.get(f"strength_val_slider_{sub_id}", 3)
            is_self_leveling_mass = (sub_substrate == "masa samorozlewna" or temp_already_levelled == "TAK") and temp_needs_levelling == "NIE"
            _lam_c20 = flooring_type == "podłoga laminowana" and temp_strength == 3
            if is_self_leveling_mass and temp_strength >= 3 and not _lam_c20:
                whole_fleece = "NIE"
                whole_rp = "NIE"
                cork_rubber = "NIE"
            else:
                whole_fleece = whole_fl
                whole_rp = whole_rp
                cork_rubber = cork_rubber
                
            local_fleece = local_fl
            local_fleece_m2 = lf_m2
            local_fleece_reason = lf_reason
            
            # Holes
            holes = st.session_state.get(f"holes_radio_{sub_id}", "NIE")
            holes_use_plasticizer = st.session_state.get(f"holes_plast_{sub_id}", "NIE")
            h_depth_f = st.session_state.get(f"h_depth_f_{sub_id}")
            h_width_f = st.session_state.get(f"h_width_f_{sub_id}")
            h_length_f = st.session_state.get(f"h_length_f_{sub_id}")
            input_h_depth = st.session_state.get(f"input_h_depth_{sub_id}")
            input_h_width = st.session_state.get(f"input_h_width_{sub_id}")
            input_h_length = st.session_state.get(f"input_h_length_{sub_id}")
            
            hole_details = ""
            holes_depth = None
            if partial_tile_removal:
                # Ubytki po skuciu luźnych płytek – wymiary z pól „Głębokość/Szerokość/Długość ubytków”
                holes = "TAK"
                if h_depth_f and h_width_f and h_length_f:
                    hole_details = f" o wymiarach ok. {h_length_f} m x {h_width_f} cm i głębokości {h_depth_f} cm"
                holes_depth = h_depth_f
                input_h_width = h_width_f
                input_h_length = h_length_f
            elif sub_substrate == "suchy jastrych (knauf, fermacell itp.)":
                if holes == "TAK":
                    if h_depth_f and h_width_f and h_length_f:
                        hole_details = f" o wymiarach ok. {h_length_f} m x {h_width_f} cm i głębokości {h_depth_f} cm"
                    holes_depth = h_depth_f
            else:
                if holes == "TAK":
                    if input_h_depth and input_h_width and input_h_length:
                        hole_details = f" o wymiarach ok. {input_h_length} m x {input_h_width} cm i głębokości {input_h_depth} cm"
                    holes_depth = input_h_depth
            
            cracks_pek = st.session_state.get(f"input_cracks_pek_{sub_id}", "NIE")
            pek_meters = st.session_state.get(f"input_pek_meters_{sub_id}") or 0.0
            
            stabilize_elements = "NIE"
            cracks_klaw = "NIE"
            klaw_meters = 0.0
            if sub_substrate == "suchy jastrych (knauf, fermacell itp.)":
                stabilize_elements = st.session_state.get(f"dry_stabilize_{sub_id}", "NIE")
            else:
                cracks_klaw = st.session_state.get(f"input_cracks_klaw_{sub_id}", "NIE")
                klaw_meters = st.session_state.get(f"input_klaw_meters_{sub_id}") or 0.0
            
            dilatations_obw_ok = st.session_state.get(f"input_dilatations_obw_ok_{sub_id}", "TAK")
            
            # Climate & mechanical
            temp_air = st.session_state.get("input_temp_air")
            hum_air = st.session_state.get("input_hum_air")
            ventilation_type = st.session_state.get(f"input_ventilation_type_{sub_id}")
            dodatkowe_informacje = st.session_state.get(f"input_dodatkowe_informacje_{sub_id}", "")
            dodatkowe_czynnosci = st.session_state.get(f"input_dodatkowe_czynnosci_{sub_id}", "")
            
            if sub_substrate in ["suchy jastrych (knauf, fermacell itp.)", "podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB"]:
                test_hammer = ""
                test_ripper = ""
                test_brush = ""
                presso_results = []
            else:
                test_hammer = st.session_state.get(f"input_test_hammer_{sub_id}", "")
                test_ripper = st.session_state.get(f"input_test_ripper_{sub_id}", "")
                test_brush = st.session_state.get(f"input_test_brush_{sub_id}", "")
                
                presso_results = []
                for i in range(6):
                    val = st.session_state.get(f"p_{i}_{sub_id}")
                    if val is not None:
                        presso_results.append(val)
            
            strength_val = st.session_state.get(f"strength_val_slider_{sub_id}", 3)
            # Dla tych podłoży formularz nie pokazuje suwaka, tylko ustawia wytrzymałość automatycznie – protokół musi użyć tej samej wartości
            # (nie dotyczy ścieżki „podłoże już wyrównane” – tam wytrzymałość opisuje masę, nie podłoże pod nią)
            if temp_already_levelled != "TAK":
                if sub_substrate == "podłoże z płyty OSB":
                    strength_val = 5
                elif sub_substrate in ["suchy jastrych (knauf, fermacell itp.)", "podłoże drewniane (parkiet, deska)", "płytki ceramiczne"]:
                    strength_val = 4
            
            # Slider class mapping
            strength_labels = {
                1: "bardzo słaby (<0,8 N/mm²)",
                2: "słaby (0,8 - 1,3 N/mm²)",
                3: "umiarkowanie słaby (1,3 - 1,6 N/mm²)",
                4: "umiarkowanie mocny (1,6 - 1,9 N/mm²)",
                5: "mocny (≥1,9 N/mm²)"
            }
            
            masa_class = None
            if sub_substrate == "masa samorozlewna" or temp_already_levelled == "TAK":
                strength_c_map = {
                    1: "poniżej C20",
                    2: "poniżej C20",
                    3: "C20",
                    4: "C25",
                    5: "C30 i wyżej"
                }
                masa_class = strength_c_map.get(strength_val)
            
            # Images
            img_klaw = st.session_state.get(f"img_klaw_{sub_id}", [])
            img_pek = st.session_state.get(f"img_pek_{sub_id}", [])
            img_holes = st.session_state.get(f"img_holes_{sub_id}", [])
            if sub_substrate == "suchy jastrych (knauf, fermacell itp.)":
                img_holes = st.session_state.get(f"img_holes_f_{sub_id}", [])
            
            img_mech = st.session_state.get(f"img_mech_{sub_id}", [])
            img_presso = st.session_state.get(f"img_presso_{sub_id}", [])
            img_dod = st.session_state.get(f"img_dod_{sub_id}", [])
            
            # Odpowiedzi na pytania, których formularz przy obecnych odpowiedziach NIE pokazuje, nie mogą wpływać na protokół
            # (aplikacja pamięta ukryte odpowiedzi, np. po zmianie podłoża albo po zaznaczeniu wylania masy).
            if sub_substrate == "suchy jastrych (knauf, fermacell itp.)":
                # Suchy jastrych: brak pytań o pęknięcia, ubytki, miejscowe wyrównanie, matę gumowo-korkową i miejscową flizelinę
                cracks_pek = "NIE"; pek_meters = 0.0
                holes = "NIE"; hole_details = ""; holes_depth = None
                local_leveling = "NIE"; local_leveling_kg = None; local_leveling_details = ""
                cork_rubber = "NIE"; local_fleece = "NIE"; local_fleece_m2 = 0.0
                if needs_levelling == "TAK":
                    # Masa z siatką na suchym jastrychu wyklucza płytę RP i matę flizelinową (komunikat w formularzu)
                    whole_rp = "NIE"; whole_fleece = "NIE"
            elif needs_levelling == "TAK":
                # Przy wylaniu masy formularz pyta tylko o płytę RP (4aa) – bez flizeliny, maty gumowo-korkowej i miejscowej flizeliny
                whole_fleece = "NIE"; cork_rubber = "NIE"; local_fleece = "NIE"; local_fleece_m2 = 0.0
            if whole_fleece == "TAK":
                # Pytanie o miejscową flizelinę (4c) pojawia się tylko, gdy nie ma flizeliny na całości
                local_fleece = "NIE"; local_fleece_m2 = 0.0

            # Package it
            return {
                "include_cost": False, # Always false inside areas to disable individual lists
                "firma": firma,
                "flooring_type": flooring_type,
                "substrate": sub_substrate,
                "area_name": sub_name,
                "id": sub_id,
                "masa_class": masa_class,
                "area_m2": sub_area_m2,
                "klej_typ": klej_typ,
                "lvt_bottom_type": lvt_bottom_type,
                "parkiet_pattern": parkiet_pattern,
                "substrate_age_val": sub_substrate_age_val,
                "substrate_stable": stable,
                "barrier_max": barrier_max,
                "heating_exists": sub_heating_exists,
                "heating_info": heating_info,
                "heating_curing_done": heating_curing_done_val,
                "h_type": sub_h_type,
                "bruzdowane_wybor": sub_bruzdowane_wybor,
                "needs_levelling": needs_levelling,
                "leveling_thickness": leveling_thickness,
                "leveling_mesh": leveling_mesh,
                "already_levelled": temp_already_levelled,
                "szpachlowanie_laczen": szpachlowanie_laczen,
                "requires_demolition": _force_levelling,
                "partial_tile_removal": partial_tile_removal,
                "under_mass_action": st.session_state.get(f"under_mass_action_{sub_id}"),
                # Masa wymuszona przez ogrzewanie (bruzdowane → masa, elektryczne powierzchniowe): technologia opisana w bloku ogrzewania
                "forced_by_heating": (sub_heating_exists == "TAK" and (sub_h_type == "elektryczne (powierzchniowe)" or (sub_h_type == "bruzdowane" and sub_bruzdowane_wybor == "masa samorozlewna"))),
                "skip_standard_leveling": (sub_heating_exists == "TAK" and (sub_h_type == "elektryczne (powierzchniowe)" or (sub_h_type == "bruzdowane" and sub_bruzdowane_wybor == "masa samorozlewna"))),
                "has_adhesive_residues": temp_has_adhesive_residues,
                "local_leveling": local_leveling,
                "local_leveling_kg": local_leveling_kg,
                "local_leveling_details": local_leveling_details,
                "local_leveling_use_plasticizer": local_leveling_use_plasticizer,
                "whole_fleece": whole_fleece,
                "whole_rp": whole_rp,
                "cork_rubber_mat": cork_rubber,
                "local_fleece": local_fleece,
                "local_fleece_m2": local_fleece_m2,
                "local_fleece_reason": local_fleece_reason,
                "dilatations_obw_ok": dilatations_obw_ok,
                "cracks_klaw": cracks_klaw,
                "klaw_meters": klaw_meters,
                "cracks_pek": cracks_pek,
                "pek_meters": pek_meters,
                "stabilize_elements": stabilize_elements,
                "holes": holes,
                "holes_use_plasticizer": holes_use_plasticizer,
                "holes_depth": holes_depth,
                "holes_width": h_width_f if sub_substrate == "suchy jastrych (knauf, fermacell itp.)" else input_h_width,
                "holes_length": h_length_f if sub_substrate == "suchy jastrych (knauf, fermacell itp.)" else input_h_length,
                "hole_details": hole_details,
                "ventilation_type": ventilation_type,
                "dodatkowe_informacje": dodatkowe_informacje,
                "dodatkowe_czynnosci": dodatkowe_czynnosci,
                "moisture": moisture,
                "jastrych_moisture": jastrych_moisture,
                "podklad_moisture": podklad_moisture,
                "emissions_test": emissions_test,
                "limit": limit,
                "curing_not_done": (sub_heating_exists == "TAK" and heating_curing_done_val == "NIE"),
                "is_moisture_neg": is_moisture_high,
                "norm_val_bracket": f"({limit}% CM)" if sub_substrate != "masa samorozlewna" else "(stan: sucha)",
                "decision_after_cure": decision_after_cure,
                "needs_drying_action": needs_drying_action,
                "test_hammer": test_hammer,
                "test_ripper": test_ripper,
                "test_brush": test_brush,
                "strength_labels": strength_labels,
                "strength_val": strength_val,
                "temp_air": temp_air,
                "hum_air": hum_air,
                "presso_results": presso_results,
                "images": {
                    "Klawiszujące dylatacje": img_klaw if img_klaw else [],
                    "Pęknięcia podłoża": img_pek if img_pek else [],
                    "Ubytki w podłożu": img_holes if img_holes else [],
                    "Testy mechaniczne": img_mech if img_mech else [],
                    "PressoMess": img_presso if img_presso else [],
                    "Dodatkowe zdjęcia": img_dod if img_dod else []
                }
            }

        def check_validation_for_dane(dane, flooring_type, klej_typ):
            if dane.get("demolition_stop"):
                return None, set()
            substrate = dane["substrate"]
            temp_already_levelled = dane["already_levelled"]
            moisture = dane["moisture"]
            jastrych_moisture = dane["jastrych_moisture"]
            podklad_moisture = dane["podklad_moisture"]
            emissions_test = dane["emissions_test"]
            needs_levelling = dane["needs_levelling"]
            already_levelled = dane["already_levelled"]
            szpachlowanie_laczen = dane["szpachlowanie_laczen"]
            strength_val = dane["strength_val"]
            decision_after_cure = dane["decision_after_cure"]
            
            is_very_weak = (substrate == "masa samorozlewna" or already_levelled == "TAK") and strength_val == 1 and needs_levelling == "TAK"
            if is_very_weak:
                return "⚠️ **Błąd technologiczny:** Brak możliwości wylania nowej masy na istniejącą, bardzo słabą masę. Konieczne jest jej usunięcie (zerwanie) przed wylaniem nowej warstwy.", set()

            err = None
            hl = set()
            
            if not substrate:
                return "Proszę wybrać rodzaj podłoża w sekcji głównej (Punkt 1: Rodzaj podłoża)!", {"input_substrate"}
                
            _substrate_no_moisture = substrate in ["podłoże drewniane (parkiet, deska)", "podłoże z płyty OSB", "płytki ceramiczne", "suchy jastrych (knauf, fermacell itp.)"]
            
            if substrate == "podłoże drewniane (parkiet, deska)" and dane.get("substrate_stable") is None:
                err = "Proszę określić stabilność podłoża w sekcji głównej (Punkt 1a: Stabilność podłoża)!"
                hl = {"substrate_stable"}
            elif (substrate == "masa samorozlewna" or temp_already_levelled == "TAK") and moisture is None:
                if substrate == "masa samorozlewna":
                    err = "Proszę określić wilgotność masy samorozlewnej w sekcji \"Wilgotność podłoża\" (Punkt 3: Ocena wilgotności masy samorozlewnej)!"
                    hl = {"masa_moisture_radio"}
                else:
                    err = "Proszę określić wilgotność masy samorozlewnej w sekcji \"Dodatkowe czynności przygotowawcze\" (Punkt 4/4a: Ocena wilgotności masy samorozlewnej)!"
                    hl = {"already_lev_moisture"}
            elif temp_already_levelled == "TAK" and not _substrate_no_moisture and substrate != "masa samorozlewna" and jastrych_moisture is None:
                if substrate == "płyta fundamentowa":
                    err = "Proszę podać poziom wilgoci płyty fundamentowej pod masą w sekcji \"Wilgotność podłoża\" (Punkt 3: Poziom wilgoci płyty fundamentowej pod masą)!"
                else:
                    err = "Proszę podać poziom wilgoci jastrychu pod masą w sekcji \"Wilgotność podłoża\" (Punkt 3: Poziom wilgoci jastrychu pod masą)!"
                hl = {"jastrych_moisture_val"}
            elif substrate == "masa samorozlewna" and podklad_moisture is None:
                err = "Proszę określić wilgotność podkładu pod masą w sekcji \"Wilgotność podłoża\" (Punkt 2a: Ocena wilgotności podkładu pod masą)!"
                hl = {"podklad_moisture_radio"}
            elif moisture is None and not _substrate_no_moisture and substrate != "masa samorozlewna" and temp_already_levelled != "TAK":
                err = "Proszę podać wilgotność podłoża w sekcji \"Wilgotność podłoża\" (Punkt 3: Poziom wilgoci podłoża)!"
                hl = {"moisture_val"}
            elif substrate == "płyta fundamentowa" and emissions_test is None:
                err = "Proszę określić wynik badania emisyjności w sekcji \"Wilgotność podłoża\" (Punkt 3a: Badanie emisyjności)!"
                hl = {"em_test_val"} if temp_already_levelled == "TAK" else {"emissions_test_val"}
            elif substrate == "płyta fundamentowa" and emissions_test == "nie badano":
                err = "⚠️ **Badanie emisyjności metodą KRL jest dla płyty fundamentowej obowiązkowe.** Bez wykonanego badania KRL nie można wygenerować protokołu (Punkt 3a: Badanie emisyjności)."
                hl = {"em_test_val"} if temp_already_levelled == "TAK" else {"emissions_test_val"}
            elif not dane.get("forced_by_heating") and flooring_type in ["lvt cienkie", "pcv w rolce", "wykładzina dywanowa"] and needs_levelling == "NIE" and already_levelled == "NIE" and szpachlowanie_laczen != "TAK" and substrate not in ["suchy jastrych (knauf, fermacell itp.)", "masa samorozlewna"]:
                nazwa_map = {
                    "lvt cienkie": "LVT cienkie",
                    "pcv w rolce": "PCV w rolce",
                    "wykładzina dywanowa": "wykładzinę dywanową"
                }
                nazwa = nazwa_map.get(flooring_type, flooring_type)
                err = f"⚠️ **Błąd:** Pod okładzinę {nazwa} wymagane jest wyrównanie podłoża. Proszę przejść do sekcji \"Dodatkowe czynności przygotowawcze\" i uzupełnić Punkt 4/4a (zaznaczyć wylanie masy lub wcześniejsze wyrównanie)."
                hl = {"needs_lev_radio", "already_lev_radio"}
            elif needs_levelling == "TAK" and not dane.get("forced_by_heating") and (dane.get("leveling_thickness") is None or dane.get("leveling_thickness") <= 0):
                if flooring_type == "lvt cienkie":
                    err = "⚠️ **Błąd:** Pod okładzinę LVT cienkie wymagane jest wylanie masy samorozlewnej. Proszę przejść do sekcji \"Dodatkowe czynności przygotowawcze\" i podać planowaną grubość masy (grubość musi być większa niż 0 mm)."
                    hl = {"lvt_lev_thick"}
                elif substrate == "suchy jastrych (knauf, fermacell itp.)":
                    err = "⚠️ **Błąd:** Zaznaczono konieczność wylania masy samopoziomującej na suchym jastrychu. Proszę przejść do sekcji \"Dodatkowe czynności przygotowawcze\" i podać planowaną grubość masy w Punkcie 4a."
                    hl = {"dry_res_thick"}
                else:
                    err = "⚠️ **Błąd:** Zaznaczono planowane wyrównanie podłoża masą samorozlewną. Proszę przejść do sekcji \"Dodatkowe czynności przygotowawcze\" i podać planowaną grubość masy w Punkcie 4a."
                    hl = {"lev_thick_other"}
            elif decision_after_cure == "Wykonanie bariery przeciwwilgociowej" and strength_val == 1 and not dane.get("curing_not_done") and substrate != "płyta fundamentowa":  # płyta: PS 275, potem bariera
                err = "⚠️ **Błąd technologiczny:** Jeśli podłoże jest bardzo słabe, **nie można** wykonać bariery przeciwwilgociowej (niezależnie od tego, czy wylewamy masę, czy kleimy bezpośrednio). **Musisz doprowadzić jastrych do normatywnego poziomu wilgoci**, aby móc go zagruntować i wzmocnić. Zmień opcję w sekcji \"Wilgotność podłoża\" (pytanie o postępowanie z podwyższoną wilgocią) na osuszanie."
                hl = set()
                
            # Przy kardynalnym błędzie wilgoci (brak możliwości montażu) wymagania co do kleju/wytrzymałości masy nie mają znaczenia
            if not err and not is_cardinal_moisture_error(dane):
                masa_error = None
                masa_class = dane.get("masa_class")
                if (substrate == "masa samorozlewna" or temp_already_levelled == "TAK") and masa_class and needs_levelling == "NIE":
                    class_val = 0
                    if "poniżej" in masa_class.lower() or "ponizej" in masa_class.lower():
                        class_val = 15
                    elif any(w in masa_class.lower() for w in ["powyżej", "powyzej", "wyżej", "wyzej"]):
                        class_val = 35
                    else:
                        try:
                            class_val = int(masa_class.replace("C", "").strip())
                        except ValueError:
                            class_val = 0
                    
                    has_bypass = (dane.get("whole_fleece") == "TAK" or dane.get("whole_rp") == "TAK")
                    if has_bypass:
                        pass
                    elif class_val < 20:
                        masa_error = "⚠️ **Błąd technologiczny:** Masa poniżej C20 stanowi nienormatywne podłoże do klejenia jakichkolwiek okładzin. Podłoże jest nienormatywnie słabe i wymaga wzmocnienia (zweryfikuj parametry wytrzymałości w sekcji \"11. Testy mechaniczne i Wytrzymałość\"). Istnieje możliwość uzbrojenia podłoża matą flizelinową WAKOL EM 140 lub płytą poliestrową/RP (👉 zaznacz w sekcji „🛠️ Dodatkowe czynności przygotowawcze”: punkt 4aa – płyta RP lub 4b – mata flizelinowa)."
                    elif flooring_type in ["deska lita", "lity parkiet", "mozaika drewniana"] and class_val < 30:
                        if klej_typ != "elastyczny":
                            masa_error = f"⚠️ **Błąd technologiczny:** Przy wytrzymałości masy {masa_class} konieczne jest użycie kleju elastycznego pod {flooring_type}. Zmień rodzaj kleju na górze strony."
                    elif flooring_type == "deska warstwowa" and class_val < 25:
                        if klej_typ != "elastyczny":
                            masa_error = f"⚠️ **Błąd technologiczny:** Przy wytrzymałości masy {masa_class} konieczne jest użycie kleju elastycznego pod {flooring_type}. Zmień rodzaj kleju na górze strony."
                if masa_error:
                    err = masa_error
                    
            return err, hl

        def render_combined_potrzebne_materialy(global_materials, include_cost, rep):
            if not global_materials: return
            if not include_cost: return

            rep.write("\n**Kosztorys materiałowy zbiorczy – pełne opakowania (Netto)**")
            total2 = 0.0
            for m in global_materials:
                if m.get('price_per_unit', 0) > 0:
                    line, cost = _kosztorys_line_v2(m)
                    rep.write(line)
                    total2 += cost
                else:
                    unit = m.get('unit', 'kg')
                    combo = m.get('combo', f"{m['bought_qty']} {unit}")
                    rep.write(f"- {m['name']}: {combo} — cena do ustalenia")
            rep.write(f"**RAZEM NETTO: {total2:.2f} PLN**")

        # MULTI-SUBSTRATE VALIDATION
        err = None
        hl = set()
        error_sub_idx = -1
        
        list_of_dane_protokolow = []
        for idx in range(len(st.session_state.substrates)):
            dane = get_dane_for_substrate(idx)
            list_of_dane_protokolow.append(dane)
            err, hl = check_validation_for_dane(dane, flooring_type, klej_typ)
            if err is not None:
                error_sub_idx = idx
                break
                
        if err is not None:
            st.session_state.active_sub_idx = error_sub_idx
            sub_name = st.session_state.substrates[error_sub_idx]["area_name"]
            st.session_state.validation_error_msg = f"Obszar '{sub_name}': {err}"
            st.session_state.highlight_fields = hl
            # Kasujemy flagę generowania – inaczej po st.rerun() walidacja odpala się w kółko (nieskończona pętla)
            st.session_state["main_generated"] = False
            st.rerun()
        else:
            st.session_state.validation_error_msg = None
            st.session_state.highlight_fields = set()
            st.divider()
            insert_header()
            
            rep = ReportBuilder()
            
            # Generowanie wspólnego nagłówka do DOC/PDF
            tytul = f"Dotyczy: Protokół z oględzin inwestycji w obiekcie:\nAdres: {adres}, {miejscowosc}\nDla: {nazwa_klienta}\n\nSzanowni Państwo,\n\nW dniu {data_badania.strftime('%d.%m.%Y')} dokonano wstępnych oględzin i pomiarów wytrzymałości podłoża oraz pomiaru wilgotności przed przyklejeniem okładziny ({flooring_type}).\n\n"
            rep.write(tytul)
            
            # I. Oględziny i badania
            rep.markdown("#### **I. Oględziny i badania**")
            
            global_materials = []
            combined_images = {
                "Klawiszujące dylatacje": [],
                "Pęknięcia podłoża": [],
                "Ubytki w podłożu": [],
                "Testy mechaniczne": [],
                "PressoMess": [],
                "Dodatkowe zdjęcia": []
            }
            
            for idx, dane in enumerate(list_of_dane_protokolow):
                sub_name = dane["area_name"]
                sub_substrate = dane["substrate"]
                
                if len(list_of_dane_protokolow) > 1:
                    rep.markdown(f"\n---")
                    rep.markdown(f"### **Obszar {idx + 1}: {sub_name} ({sub_substrate})**" if sub_name else f"### **Obszar {idx + 1} ({sub_substrate})**")
                
                # Call the corresponding report generator for the area
                if dane.get("demolition_stop"):
                    render_demolition_stop(flooring_type, sub_substrate, dane["demolition_stop"], rep)
                elif flooring_type in ["deska warstwowa", "podłoga laminowana", "lity parkiet", "mozaika drewniana"]:
                    generate_report_deska_warstwowa(dane, rep)
                elif flooring_type == "deska lita":
                    generate_report_deska_lita(dane, rep)
                elif flooring_type == "lvt cienkie":
                    generate_report_lvt_cienkie(dane, rep)
                elif flooring_type == "pcv w rolce":
                    generate_report_pcv_w_rolce(dane, rep)
                elif flooring_type == "wykładzina dywanowa":
                    generate_report_wykladzina_dywanowa(dane, rep)
                elif flooring_type == "lvt grube z twardym rdzeniem":
                    generate_report_lvt_grube(dane, rep)
                else:
                    rep.error("Nieobsługiwany typ okładziny.")
                    
                # Gather materials from this area
                if dane.get("materials"):
                    for m in dane["materials"]:
                        existing = next((x for x in global_materials if x['name'] == m['name']), None)
                        if existing:
                            existing['kg'] = round(existing['kg'] + m['kg'], 2)
                        else:
                            global_materials.append(m.copy())
                            
                # Merge images
                for k, v in dane.get("images", {}).items():
                    if k in combined_images and isinstance(v, list):
                        combined_images[k].extend(v)
                        
            # Recalculate package combo and total cost based on global zsumowane quantities
            for m in global_materials:
                prod_def = None
                for key, val in PRODUCTS.items():
                    if val['name'] == m['name']:
                        prod_def = val
                        break
                if prod_def:
                    sizes = sorted(prod_def['sizes'], reverse=True)
                    unit = prod_def.get('unit', 'kg')
                    price = prod_def.get('price', 0)
                    bought_qty, combo = _calc_combo(m['kg'], sizes, unit)
                    m['bought_qty'] = bought_qty
                    m['combo'] = combo
                    m['total_cost'] = bought_qty * price
                    m['exact_cost'] = m['kg'] * price
                    
            # Render the combined costing table at the end
            render_combined_potrzebne_materialy(global_materials, include_cost, rep)
            
            rep.write("\n**Prosimy o zapoznanie się z kartami technicznymi zalecanych produktów WAKOL.**\n\nPodstawą naszego zalecenia jest stosowanie i prawidłowa obróbka wszystkich wymienionych materiałów firmy WAKOL w podanej kolejności, z zachowaniem zasad sztuki budowlanej, obowiązujących norm i instrukcji.\n\nW przypadku jakichkolwiek pytań lub wątpliwości proszę o kontakt pod numerem telefonu: 603 214 218\n\nZ poważaniem,\n\nLoba-Wakol Polska Sp. z o.o.\n" + autor)
            
            # Wyświetlenie na ekranie
            st.markdown(podlinkuj_produkty_wakol(rep.get_markdown()))
            
            st.markdown("""
    <div style="font-family: Arial, sans-serif; color: #333; max-width: 800px;">
        <div style="width: 100%; height: 4px; background-color: #005293; margin-bottom: 20px;"></div>
        <table style="width: 100%; border-collapse: collapse; margin-bottom: 25px;">
            <tr>
                <td style="width: 20%; text-align: left; vertical-align: middle;">
                    <img src="https://www.loba-wakol.pl/fileadmin/templates/images/loba_logo.png" alt="Loba" style="height: 50px; width: auto; display: block;">
                </td>
                <td style="width: 60%; text-align: center; vertical-align: middle;">
                    <h1 style="font-size: 12.5pt; margin: 0; color: #005293; text-transform: uppercase; white-space: nowrap; letter-spacing: 0.2px;">
                        LOBA-WAKOL POLSKA SPÓŁKA Z O.O.
                    </h1>
                </td>
                <td style="width: 20%; text-align: right; vertical-align: middle;">
                    <img src="https://www.loba-wakol.pl/fileadmin/templates/images/wakol_logo.png" alt="Wakol" style="height: 50px; width: auto; display: block; margin-left: auto;">
                </td>
            </tr>
        </table>
        <div style="border-top: 1px solid #005293; padding-top: 15px;">
            <table style="width: 100%; font-size: 9pt; line-height: 1.5; border-collapse: collapse;">
                <tr>
                    <td style="width: 33%; vertical-align: top;">
                        <span style="color: #005293; font-size: 8pt; font-weight: bold; display: block; margin-bottom: 4px; text-transform: uppercase;">ZARZĄD</span>
                        <strong>Stephane Moulin</strong><br>
                        <strong>Andreas Taddäus Ziobro</strong><br>
                        <a href="mailto:biuro@loba-wakol.pl" style="color: #005293; text-decoration: none;">biuro@loba-wakol.pl</a>
                    </td>
                    <td style="width: 34%; vertical-align: top; text-align: center;">
                        <span style="color: #005293; font-size: 8pt; font-weight: bold; display: block; margin-bottom: 4px; text-transform: uppercase;">ADRES FIRMY</span>
                        ul. Sławęcińska 16, Macierzysz<br>
                        05-850 Ożarów Mazowiecki<br>
                        tel.: +48 22 436 24 20<br>
                        fax: +48 22 436 24 21
                    </td>
                    <td style="width: 33%; vertical-align: top; text-align: right;">
                        <span style="color: #005293; font-size: 8pt; font-weight: bold; display: block; margin-bottom: 4px; text-transform: uppercase;">DANE REJESTROWE</span>
                        KRS: 0000163623<br>
                        NIP: 118-13-89-053<br>
                        REGON: 013285030
                    </td>
                </tr>
            </table>
        </div>
    </div>
    """, unsafe_allow_html=True)
            
            # --- KONFIGURATOR ZAMÓWIENIA MATERIAŁÓW (PEŁNE OPAKOWANIA) ---
            st.divider()
            st.markdown("<h2 style='color: #005293;'>🛒 Formularz Zamówienia Materiałów (Pełne Opakowania)</h2>", unsafe_allow_html=True)
            st.info("💡 **Na podstawie wyliczonego kosztorysu pełnych opakowań** możesz poniżej skonfigurować gotowe zamówienie klienta, podać adres wysyłki (np. adres biura lub budowy) oraz wygenerować i wysłać zamówienie.")

            target_materials = global_materials if global_materials else (list_of_dane_protokolow[0].get('materials', []) if list_of_dane_protokolow else [])
            
            if target_materials and include_cost:
                with st.expander("📦 Specyfikacja zamawianych produktów (pełne opakowania)", expanded=True):
                    order_items = []
                    total_order_netto = 0.0
                    
                    for idx, m in enumerate(target_materials):
                        if m.get('price_per_unit', 0) > 0:
                            name = m['name']
                            combo = m.get('combo', f"{m['bought_qty']} {m.get('unit', 'kg')}")
                            price = m.get('price_per_unit', 0.0)
                            bought_qty = m.get('bought_qty', 0)
                            cost = bought_qty * price
                            
                            c1, c2, c3, c4 = st.columns([3, 2, 2, 2])
                            with c1:
                                st.markdown(f"**{name}**")
                            with c2:
                                st.markdown(f"Opakowania: `{combo}`")
                            with c3:
                                st.markdown(f"Cena jedn.: `{price:.2f} PLN`")
                            with c4:
                                st.markdown(f"**{cost:.2f} PLN netto**")
                            
                            total_order_netto += cost
                            order_items.append({
                                'name': name,
                                'combo': combo,
                                'cost': cost
                            })
                    
                    total_order_brutto = total_order_netto * 1.23
                    st.markdown("---")
                    st.markdown(f"#### **Łączna wartość zamówienia:** `<span style='color:#005293;'>{total_order_netto:.2f} PLN netto</span>` ({total_order_brutto:.2f} PLN brutto z VAT 23%)", unsafe_allow_html=True)

                st.markdown("#### 🚚 Dane zamawiającego i Adres Dostawy / Wysyłki")
                col_o1, col_o2 = st.columns(2)
                with col_o1:
                    ord_client = st.text_input("Zamawiający (Klient / Firma):", value=nazwa_klienta if nazwa_klienta else "Klient", key="ord_client_field")
                    ord_contact = st.text_input("Osoba do kontaktu / Telefon:", value=f"{autor} (tel. 603 214 218)", key="ord_contact_field")
                    ord_email = st.text_input("E-mail zamawiającego / do odpowiedzi:", value="biuro@loba-wakol.pl", key="ord_email_field")
                with col_o2:
                    ord_address = st.text_input("Adres dostawy / wysyłki (np. adres biura / budowy):", value=f"{adres}, {miejscowosc}".strip(', '), key="ord_address_field")
                    ord_delivery_method = st.selectbox("Sposób wysyłki / dostawy:", [
                        "📦 Wysyłka pocztowa / kurierska na adres biura",
                        "🚚 Dostawa z rozładunkiem na plac budowy",
                        "🏢 Odbiór osobisty z magazynu Loba-Wakol"
                    ], key="ord_delivery_method_field")
                    ord_notes = st.text_input("Uwagi do zamówienia:", value="Prosimy o potwierdzenie terminu realizacji zamówienia.", key="ord_notes_field")

                # Generowanie tekstu zamówienia
                order_doc_str = f"""==================================================
ZAMÓWIENIE MATERIAŁÓW LOBA-WAKOL (PEŁNE OPAKOWANIA)
==================================================
Data zamówienia: {data_badania.strftime('%d.%m.%Y')}
Zamawiający: {ord_client}
Kontakt: {ord_contact}
E-mail: {ord_email}

ADRES DOSTAWY / WYSYŁKI:
{ord_address}
Sposób dostawy: {ord_delivery_method}
Uwagi do zamówienia: {ord_notes}

ZAMAWIANE MATERIAŁY (PEŁNE OPAKOWANIA):
"""
                for idx, item in enumerate(order_items):
                    order_doc_str += f"{idx+1}. {item['name']} -> {item['combo']} | Wartość netto: {item['cost']:.2f} PLN\n"

                order_doc_str += f"""--------------------------------------------------
ŁĄCZNA WARTOŚĆ ZAMÓWIENIA NETTO:  {total_order_netto:.2f} PLN
ŁĄCZNA WARTOŚĆ ZAMÓWIENIA BRUTTO (23% VAT): {total_order_brutto:.2f} PLN
==================================================
"""

                st.markdown("#### 📄 Treść zamówienia (gotowa do wysyłki)")
                st.text_area("Formularz Zamówienia (tekst do skopiowania):", value=order_doc_str, height=220, key="ord_text_area_field")

                import urllib.parse
                mail_subj = urllib.parse.quote(f"ZAMÓWIENIE MATERIAŁÓW - {ord_client} - {ord_address}")
                mail_body = urllib.parse.quote(order_doc_str)
                mailto_url = f"mailto:{ord_email}?subject={mail_subj}&body={mail_body}"

                c_b1, c_b2 = st.columns(2)
                with c_b1:
                    st.markdown(f'<a href="{mailto_url}" target="_blank" style="display: block; text-align: center; background-color: #005293; color: white; padding: 12px 20px; text-decoration: none; border-radius: 6px; font-weight: bold; font-size: 15px;">✉️ Wyślij zamówienie e-mailem</a>', unsafe_allow_html=True)
                with c_b2:
                    st.download_button(
                        label="📄 Pobierz Druk Zamówienia (.txt)",
                        data=order_doc_str,
                        file_name=f"Zamowienie_{ord_client.replace(' ', '_')}_{data_badania.strftime('%Y%m%d')}.txt",
                        mime="text/plain",
                        use_container_width=True,
                        key="dl_order_txt"
                    )

            st.divider()
            
            # Przyciski pobierania
            if EXPORTS_READY:
                col_d1, col_d2 = st.columns(2)
                
                safe_adres = adres.replace(' ', '_').replace('/', '_').replace('.', '')
                safe_miejscowosc = miejscowosc.replace(' ', '_').replace('/', '_').replace('.', '')
                data_str = data_badania.strftime('%d-%m-%Y')
                safe_klient = nazwa_klienta.replace(' ', '_').replace('/', '_')
                base_filename = f"{safe_adres}_{safe_miejscowosc}_Protokol_{firma}_{safe_klient}_{data_str}"
                
                with col_d1:
                    docx_file = cached_generate_docx(rep.get_markdown(), data_badania.strftime('%d.%m.%Y'), autor, combined_images)
                    st.download_button(
                        label="📄 Pobierz jako plik Word (.docx)",
                        data=docx_file,
                        file_name=f"{base_filename}.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        use_container_width=True
                    )
                with col_d2:
                    pdf_file = cached_generate_pdf(rep.get_markdown(), data_badania.strftime('%d.%m.%Y'), autor, combined_images)
                    if pdf_file:
                        st.download_button(
                            label="📕 Pobierz jako plik PDF (.pdf)",
                            data=pdf_file,
                            file_name=f"{base_filename}.pdf",
                            mime="application/pdf",
                            use_container_width=True
                        )
            else:
                st.error("⚠️ Brak bibliotek do generowania Word/PDF. Dodaj plik `requirements.txt` w swoim repozytorium na GitHubie z zawartością:\n```\npython-docx\nfpdf2\n```")
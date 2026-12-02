"""2D Chemical Structure depiction with RDKit SVG and ChEMBL fallbacks.

Authoritative source:
- ORIGINAL_REQUEST.md (Requirement R1, R5)
- PROJECT.md (Components: app/components/chem_render.py)
"""

from __future__ import annotations

import functools
import logging
from typing import Optional
import streamlit as st

logger = logging.getLogger(__name__)

# Silence RDKit's C++ parse-error chatter on stderr; invalid SMILES are handled
# by returning None/False, so the warnings are noise for our use.
try:  # pragma: no cover - best effort, depends on RDKit build
    from rdkit import RDLogger

    RDLogger.DisableLog("rdApp.*")
except Exception:  # pragma: no cover
    pass


@functools.lru_cache(maxsize=128)
def smiles_to_svg(
    smiles: str,
    width: int = 260,
    height: int = 180,
    chembl_id: Optional[str] = None,
) -> str:
    """Generates a 2D chemical structure drawing as clean transparent SVG.
    
    Tries RDKit MolDraw2DSVG locally first; gracefully falls back to ChEMBL or placeholder SVG.
    """
    if smiles and smiles.strip():
        try:
            from rdkit import Chem
            from rdkit.Chem.Draw import rdMolDraw2D

            mol = Chem.MolFromSmiles(smiles.strip())
            if mol:
                drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
                opts = drawer.drawOptions()
                opts.clearBackground = True
                opts.bondLineWidth = 2
                opts.padding = 0.08
                drawer.DrawMolecule(mol)
                drawer.FinishDrawing()
                svg_text = drawer.GetDrawingText()
                # Ensure SVG transparent background
                if "<svg" in svg_text:
                    return svg_text
        except Exception as e:
            logger.debug("Local RDKit SVG generation failed for %s: %s", smiles, e)

    # Fallback 1: ChEMBL Depiction API if ID is available
    if chembl_id and str(chembl_id).upper().startswith("CHEMBL"):
        cid = str(chembl_id).strip().upper()
        return (
            f'<div style="text-align:center;">'
            f'<img src="https://www.ebi.ac.uk/chembl/api/data/image/{cid}.svg" '
            f'width="{width}" height="{height}" alt="Estructura química {cid}" '
            f'style="background:transparent; max-width:100%; border-radius:6px;"/>'
            f'</div>'
        )

    # Fallback 2: Clean SVG Placeholder
    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'xmlns="http://www.w3.org/2000/svg" style="border:1px dashed #D9E2D5; border-radius:8px; background:#FAFCF8;">'
        f'<rect width="100%" height="100%" fill="none"/>'
        f'<text x="50%" y="45%" dominant-baseline="middle" text-anchor="middle" '
        f'fill="#4B5563" font-family="sans-serif" font-size="12" font-weight="600">🧪 Estructura 2D</text>'
        f'<text x="50%" y="60%" dominant-baseline="middle" text-anchor="middle" '
        f'fill="#9CA3AF" font-family="sans-serif" font-size="11">no disponible</text>'
        f'</svg>'
    )


def render_molecule_svg(
    smiles: str,
    chembl_id: Optional[str] = None,
    caption: str = "",
    width: int = 260,
    height: int = 180,
) -> None:
    """Renders a 2D molecule drawing reliably into the Streamlit view.

    Streamlit's ``st.markdown(..., unsafe_allow_html=True)`` sanitizes inline ``<svg>``
    and ``<img>`` content, which is why structures sometimes showed an empty box. We
    therefore render a PNG with RDKit and pass the bytes to ``st.image`` (never
    sanitized). Fallbacks: the ChEMBL depiction image by URL, then a text note.
    """
    png = smiles_to_png_bytes(smiles, width=width, height=height)
    if png is not None:
        st.image(png, caption=caption or None, width=width)
        return

    cid = str(chembl_id).strip().upper() if chembl_id else ""
    if cid.startswith("CHEMBL"):
        # st.image fetches the URL itself; no HTML sanitation involved.
        st.image(
            f"https://www.ebi.ac.uk/chembl/api/data/image/{cid}.svg",
            caption=caption or None,
            width=width,
        )
        return

    st.caption("🧪 Estructura 2D no disponible" + (f" — {caption}" if caption else ""))


@functools.lru_cache(maxsize=256)
def smiles_to_png_bytes(smiles: str, width: int = 260, height: int = 180) -> Optional[bytes]:
    """Renders a SMILES to PNG bytes with RDKit, or None if it cannot be drawn.

    PNG bytes render through ``st.image`` without any HTML sanitation, so the 2D
    structure shows consistently (unlike inline SVG via markdown).
    """
    if not smiles or not smiles.strip():
        return None
    try:
        from rdkit import Chem
        from rdkit.Chem.Draw import rdMolDraw2D

        mol = Chem.MolFromSmiles(smiles.strip())
        if mol is None:
            return None
        drawer = rdMolDraw2D.MolDraw2DCairo(width, height)
        opts = drawer.drawOptions()
        opts.clearBackground = True
        opts.bondLineWidth = 2
        opts.padding = 0.08
        drawer.DrawMolecule(mol)
        drawer.FinishDrawing()
        return drawer.GetDrawingText()
    except Exception as e:  # pragma: no cover - Cairo may be unavailable in some builds
        logger.debug("RDKit PNG generation failed for %s: %s", smiles, e)
        return None


@functools.lru_cache(maxsize=256)
def smiles_to_inchikey(smiles: str) -> Optional[str]:
    """Converts a SMILES string to a full InChIKey using RDKit (review V7).

    Returns None when the SMILES is empty or cannot be parsed. This closes the R1
    gap where SMILES input was detected but never converted, so SMILES searches
    went nowhere.
    """
    if not smiles or not smiles.strip():
        return None
    try:
        from rdkit import Chem
        from rdkit.Chem import inchi

        mol = Chem.MolFromSmiles(smiles.strip())
        if mol is None:
            return None
        key = inchi.MolToInchiKey(mol)
        return key or None
    except Exception as e:  # pragma: no cover - defensive
        logger.debug("SMILES->InChIKey conversion failed for %s: %s", smiles, e)
        return None


def is_valid_smiles(text: str) -> bool:
    """Returns True only when RDKit can parse ``text`` as a molecule.

    Used to disambiguate plain names from SMILES (e.g. 'CCO' is valid SMILES for
    ethanol, which the old character-based detector misclassified as a name).
    """
    if not text or not text.strip():
        return False
    try:
        from rdkit import Chem

        return Chem.MolFromSmiles(text.strip()) is not None
    except Exception:  # pragma: no cover - defensive
        return False

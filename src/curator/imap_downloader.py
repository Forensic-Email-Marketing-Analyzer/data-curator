"""
curator/imap_downloader.py — Módulo para descargar correos vía IMAP.
"""

import imaplib
import os
from pathlib import Path
from typing import Optional, List, Set, Dict

from rich.console import Console
from rich.table import Table
from rich.progress import track
from rich import box

import questionary
from questionary import Choice, Separator
from rich.prompt import Confirm, IntPrompt
from rich.panel import Panel

console = Console()

ENTITIES_CATALOG = [
    {
        "category": "🏦 BANCA E INSTITUCIONES FINANCIERAS",
        "name": "BancoEstado",
        "domains": ["bancoestado.cl", "correo.bancoestado.cl", "correobancoestado.cl", "regularizacion.bancoestado.cl"],
        "keywords": ["banco estado", "bancoestado"]
    },
    {
        "category": "🏦 BANCA E INSTITUCIONES FINANCIERAS",
        "name": "Banco de Chile / Edwards",
        "domains": ["bancochile.cl", "e.bancochile.cl", "comercial.bancochile.cl", "bancoedwards.cl"],
        "keywords": ["banco chile", "bancochile", "banco edwards"]
    },
    {
        "category": "🏦 BANCA E INSTITUCIONES FINANCIERAS",
        "name": "Banco Santander",
        "domains": ["santander.cl", "risk.santander.cl", "mensajeria.santander.cl"],
        "keywords": ["santander", "banco santander"]
    },
    {
        "category": "🏦 BANCA E INSTITUCIONES FINANCIERAS",
        "name": "Banco BCI / MACH",
        "domains": ["bci.cl", "info.bci.cl", "tbci.cl", "mail.machbank.cl", "somosmach.com", "mail.somosmach.com"],
        "keywords": ["bci", "mach"]
    },
    {
        "category": "🏦 BANCA E INSTITUCIONES FINANCIERAS",
        "name": "Banco Falabella / CMR",
        "domains": ["bancofalabella.cl", "cl.bancofalabella.com", "cmr.cl", "cl.cmrfalabella.com"],
        "keywords": ["banco falabella", "cmr falabella"]
    },
    {
        "category": "🏦 BANCA E INSTITUCIONES FINANCIERAS",
        "name": "Scotiabank",
        "domains": ["scotiabank.cl", "hola.scotiabank.cl"],
        "keywords": ["scotiabank"]
    },
    {
        "category": "🏦 BANCA E INSTITUCIONES FINANCIERAS",
        "name": "Banco Itaú",
        "domains": ["itau.cl"],
        "keywords": ["itau"]
    },
    {
        "category": "🏦 BANCA E INSTITUCIONES FINANCIERAS",
        "name": "Coopeuch",
        "domains": ["coopeuch.cl", "transaccionalcoopeuch.com"],
        "keywords": ["coopeuch"]
    },
    {
        "category": "💳 FINTECHS Y MEDIOS DE PAGO",
        "name": "Tenpo",
        "domains": ["tenpo.cl"],
        "keywords": ["tenpo"]
    },
    {
        "category": "💳 FINTECHS Y MEDIOS DE PAGO",
        "name": "Servipag",
        "domains": ["servipag.cl", "servipag.com"],
        "keywords": ["servipag"]
    },
    {
        "category": "💳 FINTECHS Y MEDIOS DE PAGO",
        "name": "Flow",
        "domains": ["flow.cl"],
        "keywords": ["flow.cl", "flow"]
    },
    {
        "category": "💳 FINTECHS Y MEDIOS DE PAGO",
        "name": "Unired",
        "domains": ["pagos.unired.cl", "infounired.pagototal.cl"],
        "keywords": ["unired"]
    },
    {
        "category": "💳 FINTECHS Y MEDIOS DE PAGO",
        "name": "Prex / Khipu",
        "domains": ["prexcard.cl", "khipu.com"],
        "keywords": ["prex", "khipu"]
    },
    {
        "category": "💳 FINTECHS Y MEDIOS DE PAGO",
        "name": "PayPal",
        "domains": ["paypal.com", "emails.paypal.com", "intl.paypal.com", "mail.paypal.com"],
        "keywords": ["paypal"]
    },
    {
        "category": "📊 PREVISIÓN Y AFPS",
        "name": "AFP Habitat",
        "domains": ["afphabitat.cl", "email.afphabitat.cl", "informaciones.afphabitat.cl"],
        "keywords": ["afp habitat", "habitat"]
    },
    {
        "category": "📊 PREVISIÓN Y AFPS",
        "name": "AFP ProVida",
        "domains": ["provida.cl", "inf.provida.cl"],
        "keywords": ["provida", "afp provida"]
    },
    {
        "category": "📊 PREVISIÓN Y AFPS",
        "name": "UnoAFP / AFP Modelo",
        "domains": ["unoafp.cl", "afpmodelo.cl"],
        "keywords": ["unoafp", "uno afp", "afp modelo"]
    },
    {
        "category": "🛍️ RETAIL Y E-COMMERCE",
        "name": "Falabella / Sodimac",
        "domains": ["falabella.com", "cl.falabella.com", "mail.falabella.com", "sodimac.cl", "mail.sodimac.com"],
        "keywords": ["falabella", "sodimac"]
    },
    {
        "category": "🛍️ RETAIL Y E-COMMERCE",
        "name": "MercadoLibre / MercadoPago",
        "domains": ["mercadolibre.cl", "mercadolibre.com", "mercadopago.com", "r.mercadolibre.cl", "a.mercadolibre.cl"],
        "keywords": ["mercadolibre", "mercadopago"]
    },
    {
        "category": "🛍️ RETAIL Y E-COMMERCE",
        "name": "Paris / Cencosud",
        "domains": ["paris.cl", "mail.paris.cl", "clientes.paris.cl", "cencosud.cl"],
        "keywords": ["paris", "cencosud"]
    },
    {
        "category": "🛍️ RETAIL Y E-COMMERCE",
        "name": "Ripley",
        "domains": ["ripley.cl", "mensajetarjetaripley.cl", "postventa.ripley.cl"],
        "keywords": ["ripley"]
    },
    {
        "category": "🛍️ RETAIL Y E-COMMERCE",
        "name": "Hites",
        "domains": ["hites.com", "marketing.hites.com", "tarjeta.hites.com", "hites.cl"],
        "keywords": ["hites"]
    },
    {
        "category": "🛍️ RETAIL Y E-COMMERCE",
        "name": "Abcdin / Dafiti / Cruz Verde",
        "domains": ["abcdin.cl", "dafiti.cl", "news.email.dafiti.cl", "cruzverde.cl", "mailcruzverde.cl"],
        "keywords": ["abcdin", "dafiti", "cruz verde"]
    },
    {
        "category": "📱 TELECOMUNICACIONES",
        "name": "Entel",
        "domains": ["entel.cl"],
        "keywords": ["entel"]
    },
    {
        "category": "📱 TELECOMUNICACIONES",
        "name": "Movistar",
        "domains": ["movistar.cl", "emailmovistar.cl", "comunicaciones.movistar.cl"],
        "keywords": ["movistar"]
    },
    {
        "category": "📱 TELECOMUNICACIONES",
        "name": "WOM",
        "domains": ["wom.cl", "news.wom.cl", "validacion.wom.cl"],
        "keywords": ["wom"]
    },
    {
        "category": "📱 TELECOMUNICACIONES",
        "name": "Claro Chile",
        "domains": ["clarochile.cl", "emailclarochile.cl", "servicio.emailclarochile.cl"],
        "keywords": ["claro"]
    },
    {
        "category": "☁️ SERVICIOS TECH, RRHH Y STREAMING",
        "name": "Google / Gmail",
        "domains": ["google.com", "accounts.google.com", "docs.google.com"],
        "keywords": ["google", "gmail"]
    },
    {
        "category": "☁️ SERVICIOS TECH, RRHH Y STREAMING",
        "name": "Microsoft / Outlook",
        "domains": ["microsoft.com", "accountprotection.microsoft.com", "email2.microsoft.com"],
        "keywords": ["microsoft", "outlook"]
    },
    {
        "category": "☁️ SERVICIOS TECH, RRHH Y STREAMING",
        "name": "Netflix / Spotify / Amazon",
        "domains": ["netflix.com", "join.netflix.com", "spotify.com", "amazon.com", "bounces.amazon.com"],
        "keywords": ["netflix", "spotify", "amazon"]
    },
    {
        "category": "☁️ SERVICIOS TECH, RRHH Y STREAMING",
        "name": "Buk / Talana (SaaS RRHH)",
        "domains": ["buk.cl", "mail.buk.cl", "app.buk.cl", "talana.com", "mail.talana.com"],
        "keywords": ["buk", "talana"]
    },
    {
        "category": "☁️ SERVICIOS TECH, RRHH Y STREAMING",
        "name": "Uber / PedidosYa",
        "domains": ["uber.com", "email.uber.com", "pedidosya.com", "em.pedidosya.com"],
        "keywords": ["uber", "pedidosya"]
    },
    {
        "category": "☁️ SERVICIOS TECH, RRHH Y STREAMING",
        "name": "LinkedIn / Twitter / Steam",
        "domains": ["linkedin.com", "twitter.com", "x.com", "steampowered.com"],
        "keywords": ["linkedin", "twitter", "steam"]
    },
    {
        "category": "🏛️ TRÁMITES PÚBLICOS Y SEGURIDAD",
        "name": "SII / Acepta / Verisure",
        "domains": ["sii.cl", "e.sii.cl", "acepta.com", "paperless.cl", "verisure.cl", "verisure.trytoku.com"],
        "keywords": ["sii", "acepta", "verisure"]
    },
    {
        "category": "🔑 SEGURIDAD TRANSACCIONAL",
        "name": "Keywords de Seguridad (clave, transferencia, bloqueo...)",
        "domains": [],
        "keywords": ["banco", "cuenta", "clave", "transferencia", "factura", "pago", "tarjeta", "credito", "bloqueo", "verificacion", "seguridad", "urgente", "comprobante", "boleta", "suspension"]
    }
]

ENTITY_CHOICES = ENTITIES_CATALOG


def _safe_imap_search(mail: imaplib.IMAP4_SSL, criterion: str, value: str) -> List[bytes]:
    """Ejecuta una búsqueda IMAP segura manejando codificación UTF-8 y ASCII sin lanzar excepciones."""
    # 1. Intentar con charset UTF-8
    try:
        st, sdata = mail.search("UTF-8", f'{criterion} "{value}"')
        if st == "OK" and sdata[0]:
            return sdata[0].split()
    except Exception:
        pass

    # 2. Intentar en modo estándar (ASCII limpio)
    try:
        clean_val = value.encode("ascii", "ignore").decode("ascii")
        if clean_val:
            st, sdata = mail.search(None, f'{criterion} "{clean_val}"')
            if st == "OK" and sdata[0]:
                return sdata[0].split()
    except Exception:
        pass

    return []


def _download_msg_ids(
    mail: imaplib.IMAP4_SSL,
    msg_ids: List[bytes],
    out_dir: Path,
    downloaded_set: Set[bytes],
    max_emails: Optional[int],
    desc: str = "Descargando"
) -> int:
    """Descarga una lista de msg_ids en el out_dir y actualiza el downloaded_set.
    Si un correo ya existe en disco (.eml), no lo vuelve a pedir a la red para ahorrar tiempo."""
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    
    # Filtrar los que ya procesamos en otra categoría durante esta ejecución
    new_ids = [m for m in msg_ids if m not in downloaded_set]
    if not new_ids:
        return 0

    if max_emails is not None:
        new_ids = new_ids[-max_emails:]
        
    for msg_id in track(new_ids, description=desc):
        file_name = f"{msg_id.decode('utf-8')}.eml"
        file_path = out_dir / file_name

        # Si ya existe en disco y tiene contenido válido, lo conservamos sin re-descargar
        if file_path.exists() and file_path.stat().st_size > 0:
            downloaded_set.add(msg_id)
            count += 1
            continue

        status, fetch_data = mail.fetch(msg_id, "(RFC822)")
        if status != "OK":
            console.print(f"[yellow]⚠️ Error descargando mensaje ID {msg_id}[/]")
            continue

        raw_email = None
        for response_part in fetch_data:
            if isinstance(response_part, tuple):
                raw_email = response_part[1]
                break
        
        if raw_email is None:
            continue

        with open(file_path, "wb") as f:
            f.write(raw_email)
            
        downloaded_set.add(msg_id)
        count += 1
        
    return count


def interactive_scan_and_download(
    user: str,
    password: str,
    server: str = "imap.gmail.com",
    folder: str = "INBOX",
    out_dir: Path = Path("data/raw_imap"),
    max_emails: Optional[int] = None,
) -> int:
    """
    Fase 1: Escanea el buzón IMAP contando cuántos correos existen para cada entidad/filtro.
    Fase 2: Presenta el menú compacto con casillas [ ] / [X] mostrando ÚNICAMENTE las entidades que tienen correos.
    Fase 3: Descarga únicamente las entidades seleccionadas por el usuario.
    """
    user_dir = out_dir / user
    user_dir.mkdir(parents=True, exist_ok=True)

    console.print(f"[dim]Conectando a {server} vía SSL...[/]")
    try:
        mail = imaplib.IMAP4_SSL(server)
        mail.login(user, password)
        console.print(f"[green]✅ Logueado como {user}[/]")
    except Exception as e:
        raise RuntimeError(f"Error conectando o autenticando en IMAP: {e}")

    try:
        status, messages = mail.select(folder, readonly=True)
        if status != "OK":
            raise RuntimeError(f"No se pudo seleccionar el folder {folder}: {messages}")

        console.print("\n[bold cyan]🔍 Escaneando buzón en segundo plano...[/]")
        
        scanned_data: Dict[str, Dict[str, any]] = {}
        all_unique_found: Set[bytes] = set()

        with console.status("[bold cyan]Consultando estadísticas...[/]", spinner="dots"):
            for item in ENTITIES_CATALOG:
                name = item["name"]
                cat = item["category"]
                domains = item.get("domains", [])
                keywords = item.get("keywords", [])

                entity_ids: Set[bytes] = set()

                for dom in domains:
                    ids = _safe_imap_search(mail, "FROM", dom)
                    if ids:
                        entity_ids.update(ids)

                for kw in keywords:
                    ids = _safe_imap_search(mail, "SUBJECT", kw)
                    if ids:
                        entity_ids.update(ids)

                scanned_data[name] = {
                    "category": cat,
                    "name": name,
                    "ids": list(entity_ids),
                    "count": len(entity_ids)
                }
                all_unique_found.update(entity_ids)

        # Filtrar solo entidades que tienen correos (> 0)
        available_entities = [item for item in ENTITIES_CATALOG if scanned_data[item["name"]]["count"] > 0]
        total_unique_count = len(all_unique_found)

        if not available_entities:
            console.print("[yellow]No se encontraron correos para ninguna entidad en este buzón.[/]")
            return 0

        console.print(f"[green]✅ Encontrados [bold cyan]{total_unique_count}[/] correos en [bold cyan]{len(available_entities)}[/] entidades distintas.\n")

        # Construir menú limpio y compacto
        choices = []
        choices.append(Choice(f"🚀 SELECCIONAR TODO  (Total: {total_unique_count} correos)", value="__ALL_NON_EMPTY__"))
        choices.append(Separator("─" * 48))

        for item in available_entities:
            name = item["name"]
            count = scanned_data[name]["count"]
            label = f"{name:<30} │ {count:>4} correos"
            choices.append(Choice(label, value=name))

        selected_names = questionary.checkbox(
            "Selecciona qué entidades descargar:",
            choices=choices,
            instruction="(Espacio para marcar, 'a' para todos, Enter para descargar)",
            style=questionary.Style([
                ('qmark', 'fg:#00ffff bold'),
                ('question', 'bold'),
                ('answer', 'fg:#00ff00 bold'),
                ('pointer', 'fg:#00ffff bold'),
                ('highlighted', 'fg:#00ffff bold'),
                ('selected', 'fg:#00ff00 bold'),
                ('separator', 'fg:#666666'),
            ])
        ).ask()

        if not selected_names:
            console.print("[yellow]No seleccionaste ningún filtro. Operación cancelada.[/]")
            return 0

        # Resolver entidades elegidas
        if "__ALL_NON_EMPTY__" in selected_names:
            final_selected_entities = [item["name"] for item in available_entities]
        else:
            final_selected_entities = [name for name in selected_names if name in scanned_data]

        if not final_selected_entities:
            console.print("[yellow]Ninguna entidad seleccionada.[/]")
            return 0

        # Preguntar por límite opcional
        console.print()
        use_limit = Confirm.ask("¿Deseas aplicar un límite máximo de correos por entidad?", default=False)
        effective_max = None
        if use_limit:
            effective_max = IntPrompt.ask("Límite de correos por entidad", default=50)

        # Mostrar tabla resumen antes de descargar
        summary_table = Table(title="📋 Descarga en Curso", box=box.ROUNDED)
        summary_table.add_column("Entidad Seleccionada", style="cyan")
        summary_table.add_column("Correos en Buzón", justify="right", style="magenta")
        summary_table.add_column("A Descargar", justify="right", style="green")

        total_to_download_est = 0
        for name in final_selected_entities:
            c = scanned_data[name]["count"]
            to_dl = min(c, effective_max) if effective_max else c
            total_to_download_est += to_dl
            summary_table.add_row(name, str(c), str(to_dl))

        console.print(summary_table)

        # Fase 2: Descarga real
        console.print("\n[bold cyan]🚀 Fase 2: Descargando correos seleccionados...[/]")
        total_downloaded = 0
        downloaded_set: Set[bytes] = set()

        for name in final_selected_entities:
            ids = scanned_data[name]["ids"]
            if not ids:
                continue

            folder_name = name.replace("/", "-").replace(" ", "_")
            c = _download_msg_ids(
                mail=mail,
                msg_ids=ids,
                out_dir=user_dir / folder_name,
                downloaded_set=downloaded_set,
                max_emails=effective_max,
                desc=f"Descargando [cyan]'{name}'[/]"
            )
            total_downloaded += c

        console.print(f"\n[bold green]✅ Descarga completa. Se guardaron {total_downloaded} correos en {user_dir}[/]")
        return total_downloaded

    finally:
        try:
            mail.close()
        except:
            pass
        mail.logout()


def download_emails(
    user: str,
    password: str,
    keywords: Optional[List[str]] = None,
    domains: Optional[List[str]] = None,
    server: str = "imap.gmail.com",
    folder: str = "INBOX",
    out_dir: Path = Path("data/raw_imap"),
    max_emails: Optional[int] = None,
) -> int:
    """
    Descarga correos directamente por keywords o dominios de forma no-interactiva.
    """
    user_dir = out_dir / user
    user_dir.mkdir(parents=True, exist_ok=True)

    console.print(f"[dim]Conectando a {server} vía SSL...[/]")
    try:
        mail = imaplib.IMAP4_SSL(server)
        mail.login(user, password)
        console.print(f"[green]✅ Logueado como {user}[/]")
    except Exception as e:
        raise RuntimeError(f"Error conectando o autenticando en IMAP: {e}")

    try:
        status, messages = mail.select(folder, readonly=True)
        if status != "OK":
            raise RuntimeError(f"No se pudo seleccionar el folder {folder}: {messages}")

        kw_list = keywords or []
        domain_list = domains or []
        
        findings: Dict[str, List[bytes]] = {}
        all_unique_ids: Set[bytes] = set()

        with console.status("[bold cyan]Consultando al servidor...[/]", spinner="dots"):
            if not kw_list and not domain_list:
                status, search_data = mail.search(None, "ALL")
                if status == "OK" and search_data[0]:
                    found = search_data[0].split()
                    findings["ALL"] = found
                    all_unique_ids.update(found)
            else:
                for kw in kw_list:
                    found = _safe_imap_search(mail, "SUBJECT", kw)
                    if found:
                        findings[kw] = found
                        all_unique_ids.update(found)

                for dom in domain_list:
                    found = _safe_imap_search(mail, "FROM", dom)
                    if found:
                        findings[dom] = found
                        all_unique_ids.update(found)

        if not findings:
            console.print("[yellow]No se encontraron correos con los filtros especificados.[/]")
            return 0

        total_count = 0
        downloaded_msg_ids: Set[bytes] = set()

        for category, ids_list in findings.items():
            nuevos = [m for m in ids_list if m not in downloaded_msg_ids]
            if not nuevos:
                continue
                
            c = _download_msg_ids(
                mail=mail, 
                msg_ids=ids_list, 
                out_dir=user_dir / category, 
                downloaded_set=downloaded_msg_ids, 
                max_emails=max_emails,
                desc=f"Descargando [cyan]'{category}'[/]"
            )
            total_count += c

        console.print(f"\n[bold green]✅ Descarga completa. Se guardaron {total_count} correos.[/]")
        return total_count

    finally:
        try:
            mail.close()
        except:
            pass
        mail.logout()

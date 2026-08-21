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

console = Console()

def _download_msg_ids(
    mail: imaplib.IMAP4_SSL,
    msg_ids: List[bytes],
    out_dir: Path,
    downloaded_set: Set[bytes],
    max_emails: Optional[int],
    desc: str = "Descargando"
) -> int:
    """Descarga una lista de msg_ids en el out_dir y actualiza el downloaded_set."""
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    
    # Filtrar los que ya descargamos en otra categoría
    new_ids = [m for m in msg_ids if m not in downloaded_set]
    if not new_ids:
        return 0

    if max_emails is not None:
        new_ids = new_ids[-max_emails:]
        
    for msg_id in track(new_ids, description=desc):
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

        file_name = f"{msg_id.decode('utf-8')}.eml"
        file_path = out_dir / file_name
        
        with open(file_path, "wb") as f:
            f.write(raw_email)
            
        downloaded_set.add(msg_id)
        count += 1
        
    return count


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
    Se conecta al servidor IMAP y descarga los correos que coinciden con las keywords o dominios.
    Fase 1: Escanea todo y muestra un Dashboard.
    Fase 2: Descarga agrupando en subcarpetas.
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

        console.print("\n[bold cyan]Fase 1: Escaneando buzón (Búsqueda IMAP)[/]")

        with console.status("[bold cyan]Consultando al servidor...[/]", spinner="dots"):
            if not kw_list and not domain_list:
                status, search_data = mail.search(None, "ALL")
                if status == "OK" and search_data[0]:
                    found = search_data[0].split()
                    findings["ALL"] = found
                    all_unique_ids.update(found)
            else:
                # Búsqueda por keywords
                for kw in kw_list:
                    status, search_data = mail.search(None, f'SUBJECT "{kw}"')
                    if status == "OK" and search_data[0]:
                        found = search_data[0].split()
                        if found:
                            findings[kw] = found
                            all_unique_ids.update(found)

                # Búsqueda por dominios
                for dom in domain_list:
                    status, search_data = mail.search(None, f'FROM "{dom}"')
                    if status == "OK" and search_data[0]:
                        found = search_data[0].split()
                        if found:
                            findings[dom] = found
                            all_unique_ids.update(found)

        # Mostrar Dashboard
        if not findings:
            console.print("[yellow]No se encontraron correos con los filtros especificados.[/]")
            return 0

        table = Table(title="📊 Dashboard de Resultados de Búsqueda", box=box.ROUNDED)
        table.add_column("Categoría (Filtro)", style="cyan")
        table.add_column("Correos Encontrados", justify="right", style="magenta")

        # Ordenar findings por cantidad (mayor a menor) para mejor visualización
        sorted_findings = sorted(findings.items(), key=lambda item: len(item[1]), reverse=True)

        for category, ids_list in sorted_findings:
            table.add_row(category, str(len(ids_list)))
        
        console.print(table)
        
        total_unique = len(all_unique_ids)
        console.print(f"Total de correos [bold]únicos[/bold] a descargar: [bold green]{total_unique}[/]\n")

        # Fase 2: Descarga
        console.print("[bold cyan]Fase 2: Iniciando Descargas...[/]")
        total_count = 0
        downloaded_msg_ids: Set[bytes] = set()

        for category, ids_list in sorted_findings:
            # Calcular cuántos son nuevos realmente (no descargados en otra categoría)
            nuevos = [m for m in ids_list if m not in downloaded_msg_ids]
            if not nuevos:
                console.print(f"[dim]Saltando '{category}': todos sus correos ya fueron descargados.[/]")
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

        console.print(f"\n[bold green]✅ Descarga completa. Se guardaron {total_count} correos en subcarpetas.[/]")

    finally:
        try:
            mail.close()
        except:
            pass
        mail.logout()
        
    return total_count

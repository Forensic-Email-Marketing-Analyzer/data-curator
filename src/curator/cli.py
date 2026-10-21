"""
curator/cli.py — CLI del data-curator.

Comandos:
  curate ingest --input <dir|mbox> --out <out.jsonl>      Ingesta básica
  curate ingest --input <dir> --keywords "banco,clave"     Con filtro keywords
  curate ingest --source enron --input <enron_root>        Enron corpus
  curate ingest --source kaggle --input <dataset.csv>      Kaggle CSV
  curate stats <out.jsonl>                                 Estadísticas del JSONL
  curate sample <out.jsonl> --n 5                          Ver N correos curados

Uso:
  uv run curate ingest --input /data/correos/ --keywords "banco,cuenta,clave" --out data/out.jsonl
  ETI_SALT=mysecret uv run curate ingest --input /data/enron/ --source enron --out data/enron.jsonl
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table
from rich import box
from rich.progress import track

app = typer.Typer(
    name="curate",
    help="data-curator — Pipeline ETL forense de correos (ETI project)",
    rich_markup_mode="rich",
)

console = Console()
err_console = Console(stderr=True)


@app.command()
def ingest(
    input_path: Annotated[Path, typer.Option("--input", "-i", help="Directorio de .eml, archivo .mbox o .csv")],
    output: Annotated[Path, typer.Option("--out", "-o", help="Archivo de salida .jsonl")],
    source: Annotated[str, typer.Option("--source", "-s", help="Tipo de fuente: local, enron, kaggle, mbox")] = "local",
    keywords: Annotated[Optional[str], typer.Option("--keywords", "-k", help="Keywords separadas por coma (case-insensitive)")] = None,
    keyword_fields: Annotated[str, typer.Option("--fields", help="Headers donde buscar keywords (default: subject,from)")] = "subject,from",
    domains: Annotated[Optional[str], typer.Option("--domains", help="Filtrar por dominios separados por coma")] = None,
    label: Annotated[Optional[str], typer.Option("--label", help="Etiqueta manual: legitimate, phishing, spam, unknown")] = None,
    max_emails: Annotated[Optional[int], typer.Option("--max", help="Límite de correos a procesar")] = None,
    append: Annotated[bool, typer.Option("--append", help="Agregar al archivo de salida existente")] = False,
    csv_text_col: Annotated[str, typer.Option("--csv-text-col", help="Columna de texto en CSV de Kaggle")] = "Message",
    csv_label_col: Annotated[str, typer.Option("--csv-label-col", help="Columna de etiqueta en CSV de Kaggle")] = "Category",
) -> None:
    """
    Ingesta correos desde un directorio, .mbox o .csv de Kaggle.

    Aplica filtros por keywords y/o dominio, hashea PII y exporta JSONL.
    Los correos procesados no incluyen el body (solo headers).
    """
    # Verificar que ETI_SALT está definida
    if not os.environ.get("ETI_SALT"):
        console.print(
            "[yellow]⚠️  ETI_SALT no definida. "
            "Los hashes no serán reproducibles entre corridas. "
            "Define ETI_SALT en tu entorno para análisis consistente.[/]"
        )

    if not input_path.exists():
        err_console.print(f"[red]Error: {input_path} no existe.[/]")
        raise typer.Exit(1)

    # Parsear keywords y dominios
    kw_list = [k.strip() for k in keywords.split(",") if k.strip()] if keywords else []
    domain_list = [d.strip() for d in domains.split(",") if d.strip()] if domains else []
    field_list = [f.strip() for f in keyword_fields.split(",") if f.strip()]

    if kw_list:
        console.print(f"[dim]🔍 Filtrando por keywords: {kw_list}[/]")
    if domain_list:
        console.print(f"[dim]🔍 Filtrando por dominios: {domain_list}[/]")

    # Construir filtros
    from curator.ingest import combine_filters, domain_filter, keyword_filter

    filters_list = []
    if kw_list:
        filters_list.append(keyword_filter(kw_list, fields=field_list))
    if domain_list:
        filters_list.append(domain_filter(domain_list))

    combined_filter = combine_filters(*filters_list) if filters_list else None

    # Seleccionar fuente
    console.print(f"[dim]📥 Procesando: {input_path} (fuente: {source})[/]")

    from curator.ingest import export_jsonl

    if source == "enron":
        from curator.sources.enron import iter_enron_corpus
        email_iter = iter_enron_corpus(
            input_path,
            filters=combined_filter,
            keywords=kw_list if kw_list else None,
            max_emails=max_emails,
        )

    elif source == "kaggle":
        from curator.sources.kaggle import iter_kaggle_csv
        email_iter = iter_kaggle_csv(
            input_path,
            text_column=csv_text_col,
            label_column=csv_label_col,
            filters=combined_filter,
            keywords=kw_list if kw_list else None,
            max_emails=max_emails,
        )

    elif source == "mbox" or (input_path.is_file() and input_path.suffix.lower() == ".mbox"):
        from curator.ingest import iter_mbox
        email_iter = iter_mbox(
            input_path,
            filters=combined_filter,
            keywords=kw_list if kw_list else None,
            source_dataset="mbox",
            label=label,
            label_source="manual" if label else None,
            max_emails=max_emails,
        )

    else:  # local — directorio de .eml
        from curator.ingest import iter_eml_directory
        email_iter = iter_eml_directory(
            input_path if input_path.is_dir() else input_path.parent,
            filters=combined_filter,
            keywords=kw_list if kw_list else None,
            source_dataset="local",
            label=label,
            label_source="manual" if label else None,
            max_emails=max_emails,
        )

    # Exportar con progress
    count = export_jsonl(email_iter, output, append=append)

    console.print(f"\n[green]✅ {count} correos curados exportados a: {output}[/]")
    if kw_list and count == 0:
        console.print(
            f"[yellow]Ningún correo coincidió con las keywords {kw_list}. "
            "Prueba con términos más amplios o sin el filtro de keywords.[/]"
        )


@app.command(name="fetch-imap")
def fetch_imap_cmd(
    user: Annotated[Optional[str], typer.Option("--user", "-u", help="Correo electrónico para login")] = None,
    password: Annotated[Optional[str], typer.Option("--password", "-p", help="Contraseña (preferible usar var de entorno IMAP_PASSWORD)", envvar="IMAP_PASSWORD")] = None,
    server: Annotated[str, typer.Option("--server", help="Servidor IMAP")] = "imap.gmail.com",
    folder: Annotated[str, typer.Option("--folder", help="Buzón IMAP a leer")] = "INBOX",
    keywords: Annotated[Optional[str], typer.Option("--keywords", "-k", help="Keywords separadas por coma")] = None,
    domains: Annotated[Optional[str], typer.Option("--domains", help="Filtrar por dominios separados por coma")] = None,
    all_filters: Annotated[bool, typer.Option("--all", "-a", help="Descargar todo sin mostrar menú interactivo")] = False,
    interactive: Annotated[bool, typer.Option("--interactive/--no-interactive", "-i", help="Activar menú interactivo de filtros")] = True,
    out_dir: Annotated[Path, typer.Option("--out-dir", "-o", help="Directorio de salida para los .eml")] = Path("data/raw_imap"),
    max_emails: Annotated[Optional[int], typer.Option("--max", help="Límite máximo de correos a descargar")] = None,
    auto_hash: Annotated[bool, typer.Option("--auto-hash", help="Compilar y anonimizar automáticamente el dataset al finalizar")] = False,
    salt: Annotated[Optional[str], typer.Option("--salt", help="Clave / Salt criptográfica personalizada para el hasheo de PII")] = None,
) -> None:
    """
    Descarga correos directamente desde un servidor IMAP a formato .eml.
    
    Incluye menú interactivo para seleccionar categorías de entidades (Bancos, AFPs, Retail, etc.),
    generación automática de claves criptográficas y compilación segura en JSONL/JSON (Ley 19.628).
    """
    from rich.prompt import Prompt

    if not user:
        console.print("\n[bold cyan]📧 Correo Electrónico (ej: usuario@gmail.com):[/]")
        user = Prompt.ask("👉 ").strip()
        while not user:
            user = Prompt.ask("[yellow]El correo no puede estar vacío. Ingresa tu correo[/]").strip()

    if not password:
        console.print("[bold cyan]🔑 Contraseña de Aplicación de Google (16 caracteres, ej: abcd efgh ijkl mnop):[/]")
        password = Prompt.ask("👉 ", password=True).strip()
        while not password:
            password = Prompt.ask("[yellow]La contraseña no puede estar vacía. Ingresa tu contraseña de aplicación[/]", password=True).strip()

    console.print(f"\n[bold green]Iniciando conexión IMAP ({user} @ {server})[/]")
    
    from curator.imap_downloader import download_emails, interactive_scan_and_download, ENTITIES_CATALOG, prompt_and_anonymize_dataset

    # Si estamos en modo interactivo y no se pasaron filtros manuales por argumento CLI
    if interactive and keywords is None and domains is None and not all_filters:
        try:
            count = interactive_scan_and_download(
                user=user,
                password=password,
                server=server,
                folder=folder,
                out_dir=out_dir,
                max_emails=max_emails,
                auto_hash=auto_hash,
                custom_salt=salt,
            )
            return
        except typer.Exit:
            raise
        except Exception as e:
            err_console.print(f"[red]Error durante el escaneo y descarga interactiva: {e}[/]")
            raise typer.Exit(1)

    # Modo no interactivo (CLI directo o --all)
    if keywords is not None or domains is not None:
        kw_list = [k.strip() for k in keywords.split(",")] if keywords else []
        domain_list = [d.strip() for d in domains.split(",")] if domains else []
    else:
        selected_d = set()
        selected_k = set()
        for item in ENTITIES_CATALOG:
            if isinstance(item, dict):
                selected_d.update(item.get("domains", []))
                selected_k.update(item.get("keywords", []))
        domain_list = list(selected_d)
        kw_list = list(selected_k)
    
    try:
        count = download_emails(
            user=user,
            password=password,
            keywords=kw_list,
            domains=domain_list,
            server=server,
            folder=folder,
            out_dir=out_dir,
            max_emails=max_emails,
        )
        console.print(f"\n[green]✅ Descarga finalizada: {count} correos guardados en {out_dir / user}[/]")
        if count > 0 and (interactive or auto_hash):
            prompt_and_anonymize_dataset(
                user=user,
                user_dir=out_dir / user,
                total_downloaded=count,
                default_out_dir=Path("data"),
                auto_hash=auto_hash,
                custom_salt=salt,
            )
    except Exception as e:
        err_console.print(f"[red]Error durante la descarga: {e}[/]")
        raise typer.Exit(1)


@app.command()
def stats(
    jsonl_path: Annotated[Path, typer.Argument(help="Archivo .jsonl generado por curate ingest")],
) -> None:
    """
    Muestra estadísticas del dataset curado.
    """
    if not jsonl_path.exists():
        err_console.print(f"[red]No se encontró: {jsonl_path}[/]")
        raise typer.Exit(1)

    total = 0
    by_source = {}
    by_label = {}
    with_auth = 0
    with_received = 0
    with_msgid = 0
    keyword_match_count = 0

    with open(jsonl_path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                total += 1

                src = data.get("source_dataset", "unknown")
                by_source[src] = by_source.get(src, 0) + 1

                lbl = data.get("label", "unknown")
                by_label[lbl] = by_label.get(lbl, 0) + 1

                if data.get("authentication_results_raw"):
                    with_auth += 1
                if data.get("received_hops"):
                    with_received += 1
                if data.get("message_id_raw"):
                    with_msgid += 1
                if data.get("keyword_matches"):
                    keyword_match_count += 1

            except json.JSONDecodeError:
                continue

    console.print(f"\n[bold]Dataset: {jsonl_path}[/]")
    console.print(f"Total de correos: [bold]{total}[/]")

    # Por fuente
    t1 = Table("Dataset", "Count", "%", box=box.SIMPLE, title="Por fuente")
    for src, cnt in sorted(by_source.items(), key=lambda x: -x[1]):
        t1.add_row(src, str(cnt), f"{cnt/total*100:.1f}%" if total else "0%")
    console.print(t1)

    # Por etiqueta
    t2 = Table("Label", "Count", "%", box=box.SIMPLE, title="Por etiqueta")
    for lbl, cnt in sorted(by_label.items(), key=lambda x: -x[1]):
        t2.add_row(lbl, str(cnt), f"{cnt/total*100:.1f}%" if total else "0%")
    console.print(t2)

    # Calidad de headers
    t3 = Table("Métrica", "Count", "%", box=box.SIMPLE, title="Calidad de headers")
    if total:
        t3.add_row("Con Authentication-Results", str(with_auth), f"{with_auth/total*100:.1f}%")
        t3.add_row("Con Received: headers", str(with_received), f"{with_received/total*100:.1f}%")
        t3.add_row("Con Message-ID", str(with_msgid), f"{with_msgid/total*100:.1f}%")
        t3.add_row("Con keyword match", str(keyword_match_count), f"{keyword_match_count/total*100:.1f}%")
    console.print(t3)


@app.command()
def sample(
    jsonl_path: Annotated[Path, typer.Argument(help="Archivo .jsonl a inspeccionar")],
    n: Annotated[int, typer.Option("--n", help="Número de correos a mostrar")] = 3,
) -> None:
    """
    Muestra N correos del dataset para inspección.
    """
    if not jsonl_path.exists():
        err_console.print(f"[red]No se encontró: {jsonl_path}[/]")
        raise typer.Exit(1)

    count = 0
    with open(jsonl_path, encoding="utf-8") as f:
        for line in f:
            if count >= n:
                break
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                console.print_json(json.dumps(data, indent=2, default=str))
                console.print("---")
                count += 1
            except json.JSONDecodeError:
                continue


if __name__ == "__main__":
    app()

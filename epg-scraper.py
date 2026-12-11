import os
import gzip
import xml.etree.ElementTree as ET
import requests
import logging
import json

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()],
)
logger = logging.getLogger(__name__)

name = "channels"
save_as_gz = True

output_dir = os.getcwd()
os.makedirs(output_dir, exist_ok=True)

output_file = os.path.join(output_dir, f"{name}-epg.xml")
output_file_gz = output_file + ".gz"

# TVG IDs as a dictionary {channel_name: tvg_id}
tvg_ids_dict = {
    "AMC": "AMC.HD.us2",
    "CBS Sports Golazo USA": "CBS.Sports.Network.HD.us2",
    "CNN": "CNN.HD.us2",
    "FOX Deportes": "Fox.Deportes.HD.us2",
    "FOX Sports 1 USA": "FS2.HD.us2",
    "FOX Sports 2 USA": "FS2.HD.us2",
    "HBO": "HBO.East.us2",
    "HBO 2": "HBO2.HD.us2",
    "HBO Comedy": "HBO.Comedy.HD.us2",
    "HBO Latino": "HBO.Latino.HD.us2",
    "HBO Signature": "HBO.Signature.HD.us2",
    "HBO West": "HBO.West.us2",
    "HBO Zone": "HBO.Zone.HD.us2",
    "NBA TV USA": "NBA.TV.HD.us2",
    "NBC (WNBC)": "NBC.East.Stream.us2",
    "NBCS Bay Area USA": "NBC.Sports.Bay.Area.HD.us2",
    "NBCS Boston USA": "NBC.Sports.Boston.HD.us2",
    "NBCS California USA": "NBC.Sports.California.SAT.us2",
    "NBCS Philadelphia USA": "NBC.Sports.Philadelphia.HD.us2",
    "Premier Sports": "PREMIERSPORTS1.ph",
    "Premier Sports 2 (Premier Tennis)": "PREMIERSPORTS2.ph",
    "Premier Sports 1 Ireland": "Premier.Sports.1.HD.uk",
    "Premier Sports 2 Ireland": "Premier.Sports.2.HD.uk",
    "Premier Sports Rugby": "Premier.Sports.Rugby.my",
}


def _local_name(tag):
    if not tag:
        return ""
    return tag.rsplit("}", 1)[-1]


def _iter_by_tag(root_element, tag_name):
    for element in root_element.iter():
        if _local_name(element.tag) == tag_name:
            yield element


def _find_child(element, tag_name):
    for child in list(element):
        if _local_name(child.tag) == tag_name:
            return child
    return None


def _text_or_empty(element):
    if element is None or element.text is None:
        return ""
    return element.text


def fetch_and_extract_xml(url):
    logger.info(f"Fetching XML from: {url}")
    try:
        response = requests.get(url, timeout=30)
        if response.status_code != 200:
            logger.error(f"Failed to fetch {url} - Status code: {response.status_code}")
            return None

        logger.info(f"Successfully fetched {url} - Size: {len(response.content)} bytes")

        if url.endswith(".gz"):
            try:
                logger.debug(f"Decompressing gzipped content from {url}")
                decompressed_data = gzip.decompress(response.content)
                logger.info(f"Decompressed size: {len(decompressed_data)} bytes")
                return ET.fromstring(decompressed_data)
            except Exception as e:
                logger.error(
                    f"Failed to decompress and parse XML from {url}: {e}", exc_info=True
                )
                return None
        else:
            try:
                return ET.fromstring(response.content)
            except Exception as e:
                logger.error(f"Failed to parse XML from {url}: {e}", exc_info=True)
                return None
    except requests.exceptions.Timeout:
        logger.error(f"Timeout while fetching {url}")
        return None
    except requests.exceptions.RequestException as e:
        logger.error(f"Request exception while fetching {url}: {e}", exc_info=True)
        return None
    except Exception as e:
        logger.error(f"Unexpected error while fetching {url}: {e}", exc_info=True)
        return None


def filter_and_build_epg(urls, tvg_ids_dict):
    # Extract just the TVG IDs for faster lookup
    tvg_ids = set(tvg_ids_dict.values())

    logger.info(f"Starting EPG build process with {len(tvg_ids)} TVG IDs")
    logger.info(f"Processing {len(urls)} EPG sources")

    root = ET.Element("tv")
    added_channel_ids = set()

    total_channels = 0
    total_programmes = 0
    sources_processed = 0
    sources_failed = 0

    for idx, url in enumerate(urls, 1):
        logger.info(f"[{idx}/{len(urls)}] Processing source: {url}")
        epg_data = fetch_and_extract_xml(url)

        if epg_data is None:
            logger.warning(f"Skipping source due to fetch/parse failure: {url}")
            sources_failed += 1
            continue

        sources_processed += 1
        channels_added = 0
        programmes_added = 0

        # Process channels
        for channel in _iter_by_tag(epg_data, "channel"):
            source_channel_id = channel.get("id")
            if not source_channel_id:
                continue

            if source_channel_id not in tvg_ids:
                continue

            if source_channel_id in added_channel_ids:
                continue

            logger.debug(f"Adding channel with tvg-id: {source_channel_id}")
            root.append(channel)
            added_channel_ids.add(source_channel_id)
            channels_added += 1
            total_channels += 1

        # Process programmes
        for programme in _iter_by_tag(epg_data, "programme"):
            source_channel_id = programme.get("channel")
            if source_channel_id not in tvg_ids:
                continue

            title = _find_child(programme, "title")
            if title is None:
                continue

            title_text = _text_or_empty(title)
            if title_text == "NHL Hockey" or title_text == "Live: NFL Football":
                subtitle = _find_child(programme, "sub-title")
                subtitle_text = _text_or_empty(subtitle) or "No subtitle"
                title.text = title_text + " " + subtitle_text
                logger.debug(
                    f"Modified programme title: {title_text} -> {title.text}"
                )

            root.append(programme)
            programmes_added += 1
            total_programmes += 1

        logger.info(
            f"Source complete - Channels added: {channels_added}, Programmes added: {programmes_added}"
        )

    logger.info("=" * 60)
    logger.info("EPG Build Summary:")
    logger.info(f"  Sources processed successfully: {sources_processed}/{len(urls)}")
    logger.info(f"  Sources failed: {sources_failed}/{len(urls)}")
    logger.info(f"  Total channels added: {total_channels}")
    logger.info(f"  Total programmes added: {total_programmes}")
    logger.info("=" * 60)

    # Save XML file
    try:
        tree = ET.ElementTree(root)
        tree.write(output_file, encoding="utf-8", xml_declaration=True)
        file_size = os.path.getsize(output_file)
        logger.info(f"Successfully saved EPG to: {output_file} ({file_size:,} bytes)")
    except Exception as e:
        logger.error(f"Failed to save EPG to {output_file}: {e}", exc_info=True)
        return

    # Save gzipped XML file
    if save_as_gz:
        try:
            with gzip.open(output_file_gz, "wb") as f:
                tree.write(f, encoding="utf-8", xml_declaration=True)
            gz_file_size = os.path.getsize(output_file_gz)
            compression_ratio = (
                (1 - gz_file_size / file_size) * 100 if file_size > 0 else 0
            )
            logger.info(
                f"Successfully saved compressed EPG to: {output_file_gz} ({gz_file_size:,} bytes)"
            )
            logger.info(f"Compression ratio: {compression_ratio:.1f}%")
        except Exception as e:
            logger.error(
                f"Failed to save compressed EPG to {output_file_gz}: {e}", exc_info=True
            )

    # Save JSON file
    try:
        epg_json = {}
        for programme in _iter_by_tag(root, "programme"):
            channel = programme.get("channel")
            title = _find_child(programme, "title")
            subtitle = _find_child(programme, "sub-title")
            description = _find_child(programme, "desc")
            category = _find_child(programme, "category")
            icon = _find_child(programme, "icon")
            entry = {
                "start": programme.get("start"),
                "stop": programme.get("stop"),
                "title": _text_or_empty(title),
                "subtitle": _text_or_empty(subtitle),
                "description": _text_or_empty(description),
                "category": _text_or_empty(category),
                "icon": icon.get("src") if icon is not None else "",
            }
            if channel not in epg_json:
                epg_json[channel] = []
            epg_json[channel].append(entry)

        output_file_json = os.path.join(output_dir, f"{name}-epg.json")
        with open(output_file_json, "w", encoding="utf-8") as f:
            json.dump(epg_json, f, indent=2, ensure_ascii=False)
        json_file_size = os.path.getsize(output_file_json)
        logger.info(f"Successfully saved EPG JSON to: {output_file_json} ({json_file_size:,} bytes)")

        # Save gzipped JSON file
        if save_as_gz:
            output_file_json_gz = output_file_json + ".gz"
            with gzip.open(output_file_json_gz, "wb") as f:
                f.write(json.dumps(epg_json, indent=2, ensure_ascii=False).encode("utf-8"))
            json_gz_size = os.path.getsize(output_file_json_gz)
            compression_ratio = (
                (1 - json_gz_size / json_file_size) * 100 if json_file_size > 0 else 0
            )
            logger.info(f"Successfully saved compressed EPG JSON to: {output_file_json_gz} ({json_gz_size:,} bytes)")
            logger.info(f"JSON compression ratio: {compression_ratio:.1f}%")

    except Exception as e:
        logger.error(f"Failed to save EPG JSON: {e}", exc_info=True)

urls = [
    "https://epgshare01.online/epgshare01/epg_ripper_CA2.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_PLEX1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_UK1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_IL1.xml.gz",
]

if __name__ == "__main__":
    logger.info("EPG Builder started")
    logger.info(f"Output directory: {output_dir}")

    try:
        filter_and_build_epg(urls, tvg_ids_dict)
        logger.info("EPG Builder completed successfully")
    except Exception as e:
        logger.critical(f"EPG Builder failed with critical error: {e}", exc_info=True)
        raise

import socket


def main() -> None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
            # Select the interface used by the default route without sending a packet.
            connection.connect(("192.0.2.1", 80))
            address = connection.getsockname()[0]
    except OSError as error:
        raise SystemExit("Could not determine your LAN IP. Check your network connection.") from error

    print(f"LAN IP: {address}")
    print(f"BASE_URL=http://{address}:8000")


if __name__ == "__main__":
    main()

"""The home-screen app files."""


def test_home_screen_app_files(client, make_user, sign_in):
    make_user()
    m = client.get("/media/manifest/kigaliretail.webmanifest")
    data = m.get_json(force=True)
    assert m.mimetype == "application/manifest+json"
    assert data["name"] == "Kigali Retail" and data["start_url"] == "/kigaliretail/" and data["display"] == "standalone"
    assert {i["sizes"] for i in data["icons"]} == {"192x192", "512x512"}
    assert client.get("/media/manifest/personal.webmanifest").get_json(force=True)["start_url"] == "/private/"
    assert client.get("/media/manifest/nobody.webmanifest").status_code == 404
    assert client.get("/media/icon/kigaliretail-192.png").status_code == 404     # no logo: CountWell One's icon is used
    sign_in()
    assert "/media/manifest/kigaliretail.webmanifest" in client.get("/kigaliretail/sales/").get_data(as_text=True)

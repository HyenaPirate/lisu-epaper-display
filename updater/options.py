OPTIONS = {
    "update_policy": {"type":str, "default":"notify", "choices":["manual","notify","automatic"],
                      "description":"Manual, check only, or check and install at the selected local time."},
    "update_check_interval": {"type":int, "default":21600, "minimum":900, "maximum":604800,
                              "description":"Seconds between stable GitHub release checks."},
    "update_install_hour": {"type":int, "default":3, "minimum":0, "maximum":23,
                            "description":"Automatic update hour in Pi local time."},
    "update_install_minute": {"type":int, "default":30, "minimum":0, "maximum":59,
                              "description":"Automatic update minute."},
}

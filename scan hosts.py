import paramiko

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy)
active = []
sala = input("202/203: ")
for komputer in range(1, 18):
    hostname = f"s{sala}-{str(komputer).rjust(2, "0")}"
    print(f"Testing {hostname}", end="")
    try:
        client.connect(hostname, username="user", password="", look_for_keys=False)
        client.close()
        print(" - active")
        active.append(hostname)
    except: print(" - couldn't connect")
print(", ".join(active))
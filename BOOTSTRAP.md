# Bootstrap

This document tells you how to build the k3s node again from an empty disk. Git holds the cluster state. This document holds the steps and the node settings that Git does not hold.

The values come from the running node. They were read on 2026-12-28.

**This procedure is not tested as a whole.** Each command is correct for the node as it is now, but nobody has done a full rebuild with it. Correct this document during the first rebuild.

## What Git does not hold

Get these items before you start. Without the first two, you cannot rebuild the cluster.

| Item | Where it is | Used in |
| --- | --- | --- |
| The age private key | Your offline backups | Step 7 |
| The backups of PostgreSQL and Forgejo | `/data/backup` on the HDD of the node. The USB stick in the node has a second copy. | Step 9 |
| A GitHub personal access token | You make a new one | Step 8 |
| The DHCP reservation for `192.168.2.24` | The router | Step 2 |
| Your SSH public key | Your workstation | Step 1 |

The age public key is in `.sops.yaml`. If the private key is lost, no secret in this repository can be decrypted. Then you must make a new key pair and set every secret again.

## The node

| Property | Value |
| --- | --- |
| Hardware | Dell OptiPlex, 8 CPU threads, 12 GB RAM |
| Hostname | `optiplex` |
| Operating system | Ubuntu Server 24.04 LTS |
| IP address | `192.168.2.24`, from DHCP |
| SSD, 112 GB | EFI, `/boot`, and LVM (`ubuntu-vg/ubuntu-lv`) for `/` |
| HDD, 1 TB | ext4 on the full disk (no partition table), mounted at `/data` |
| USB stick, 128 GB | ext4 on the full device, label `usb-backup`, mounted at `/mnt/usb-backup` |
| Swap | `/swap.img`, 4 GB |
| Time zone | UTC. The CronJobs set `timeZone: Europe/Amsterdam` themselves. |
| k3s | `v1.34.3+k3s1`, one server, embedded containerd |
| Flux | `v2.10.2`. Renovate updates `clusters/staging/flux-system/gotk-components.yaml`. |

The SSD holds k3s and all volumes of the `local-path` storage class (`/var/lib/rancher/k3s/storage`). The HDD holds media and the backups. The USB stick holds a second copy of the backups and of the media.

The IP address `192.168.2.24` is fixed in the manifests (image names, runner configuration) and in `registries.yaml`. A node with a different address needs changes in Git.

## Step 1: Install the operating system

1. Install Ubuntu Server 24.04 LTS on the SSD. Use the LVM layout of the installer.
2. Set the hostname to `optiplex`.
3. Make the admin user. It must have uid 1000: the backup job and Navidrome write to the HDD as uid 1000.
4. Add your SSH public key for the admin user.
5. The installer gives the root volume only a part of the disk. Give it all of the disk:

   ```sh
   sudo lvextend -r -l +100%FREE /dev/ubuntu-vg/ubuntu-lv
   ```

6. Install the updates and restart:

   ```sh
   sudo apt update && sudo apt upgrade
   sudo reboot
   ```

## Step 2: Network and firewall

1. Make sure that the router gives `192.168.2.24` to the node.
2. `ufw` is off on the node (`ENABLED=no` in `/etc/ufw/ufw.conf`). The k3s documentation recommends this. Access to the node is from the LAN only.
3. If you turn `ufw` on, allow SSH first. Then add the three rules that the k3s documentation requires:

   ```sh
   sudo ufw allow 22/tcp
   sudo ufw allow 6443/tcp
   sudo ufw allow from 10.42.0.0/16 to any
   sudo ufw allow from 10.43.0.0/16 to any
   ```

   Then also open the NodePorts that you use from the LAN.

The services use these NodePorts:

| Port | Service |
| --- | --- |
| 30050 | Audiobookshelf |
| 30090 | Linkding |
| 30282 | Wallos |
| 30285 | Forgejo HTTP and container registry |
| 30286 | Navidrome |
| 30287 | timing-tower |
| 30288 | ritregistratie |
| 30291 | Forgejo SSH |
| 30300 | Grafana |
| 30432 | PostgreSQL |
| 30880 | pr-everyday |

## Step 3: Mount the HDD and the USB stick

**Do not format the HDD or the stick if they still hold data.** They hold the backups that you need in step 9.

### The HDD

1. Find the UUID of the file system:

   ```sh
   sudo blkid /dev/sda
   ```

2. Add this line to `/etc/fstab`. Use the UUID from the command above. The UUID on 2026-12-28 was `6b700c07-c1a9-4a7b-867c-dd34932a836b`.

   ```
   /dev/disk/by-uuid/<UUID> /data ext4 defaults 0 1
   ```

3. Mount it:

   ```sh
   sudo mkdir -p /data
   sudo mount /data
   ```

Only for a new, empty HDD: make the file system first with `sudo mkfs.ext4 /dev/sda`. Then get the backups from the USB stick.

### The USB stick

The node finds the stick by its label, not by its device name. The device name changes with the port and the sequence of the disks.

1. Add this line to `/etc/fstab`:

   ```
   LABEL=usb-backup /mnt/usb-backup ext4 defaults,noatime,nofail,x-systemd.device-timeout=10s 0 2
   ```

   `nofail` and the timeout let the node start when the stick is missing or defective.

2. Mount it:

   ```sh
   sudo mkdir -p /mnt/usb-backup
   sudo systemctl daemon-reload
   sudo mount /mnt/usb-backup
   ```

Only for a new, empty stick: make the file system first. Find the device name with `lsblk -o NAME,SIZE,TRAN,LABEL`. Make sure that it is the stick: `/dev/sda` is the HDD.

```sh
sudo mkfs.ext4 -L usb-backup -m 0 /dev/<device>
```

## Step 4: Make the directories on the HDD and the stick

The pods use these directories as `hostPath` volumes. The owner must agree with the user ID of the pod.

| Directory | Owner (uid:gid) | Mode | Used by |
| --- | --- | --- | --- |
| `/data` | 1000:1000 | 755 | |
| `/data/audiobookshelf` | 33:33 | 755 | Audiobookshelf (runs as uid 33) |
| `/data/navidrome/data` | 1000:1000 | 755 | Navidrome (runs as uid 1000) |
| `/data/navidrome/music` | 1000:1000 | 755 | Navidrome |
| `/data/backup` | 1000:1000 | 700 | |
| `/data/backup/postgres` | 1000:1000 | 775 | `postgres-backup` CronJob (runs as uid 1000) |
| `/data/backup/forgejo` | 1000:1000 | 775 | `forgejo-backup` CronJob (runs as root) |
| `/mnt/usb-backup/backup` | 1000:1000 | 700 | |
| `/mnt/usb-backup/backup/postgres` | 1000:1000 | 755 | `backup-copy` CronJob (runs as root) |
| `/mnt/usb-backup/backup/forgejo` | 1000:1000 | 755 | `backup-copy` CronJob |
| `/mnt/usb-backup/media` | 0:0 | 755 | `media-copy` CronJob (runs as root) |

If the HDD and the stick are the old ones, these directories exist. Examine the owners only. For a new HDD:

```sh
sudo mkdir -p /data/audiobookshelf /data/navidrome/data /data/navidrome/music \
  /data/backup/postgres /data/backup/forgejo
sudo chown 1000:1000 /data /data/navidrome /data/navidrome/data /data/navidrome/music
sudo chown -R 1000:1000 /data/backup
sudo chown 33:33 /data/audiobookshelf
sudo chmod 700 /data/backup
sudo chmod 775 /data/backup/postgres /data/backup/forgejo
```

For a new stick:

```sh
sudo mkdir -p /mnt/usb-backup/backup/postgres /mnt/usb-backup/backup/forgejo /mnt/usb-backup/media
sudo chown -R 1000:1000 /mnt/usb-backup/backup
sudo chmod 700 /mnt/usb-backup/backup
```

The backup directories and `media` must exist before the first backup. The backup jobs use `hostPath` type `Directory`. Thus a job fails when the HDD or the stick is not mounted, and a backup cannot go to the SSD by mistake.

## Step 5: Tell containerd about the Forgejo registry

The self-built apps pull their images from the Forgejo registry on this node. The registry uses HTTP. Make this file before you install k3s.

`/etc/rancher/k3s/registries.yaml`, owner `root`, mode 644:

```yaml
mirrors:
  "192.168.2.24:30285":
    endpoint:
      - "http://192.168.2.24:30285"
configs:
  "192.168.2.24:30285":
    tls:
      insecure_skip_verify: true
```

```sh
sudo mkdir -p /etc/rancher/k3s
sudo nano /etc/rancher/k3s/registries.yaml
```

The file holds no credentials. The pods pull these images without a login.

## Step 6: Install k3s

```sh
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="v1.34.3+k3s1" sh -s - server
```

When you upgrade k3s, change the version in this document.

The packaged components are all on: CoreDNS, Traefik, ServiceLB, `local-path` storage and the metrics server. No manifest in this repository uses an Ingress, so Traefik has no routes.

A note about the service unit of the node as it is now. It starts k3s with `--disable=helm-controller`. That value is not in the list that `--disable` accepts (`coredns`, `servicelb`, `traefik`, `local-storage`, `metrics-server`, `runtimes`). The packaged Helm controller installed Traefik with this flag in place, so the flag has no effect. The command above leaves it out. The flag that stops the packaged Helm controller is `--disable-helm-controller`. Do not use it unless you also disable Traefik.

Copy the kubeconfig to the home directory of the admin user:

```sh
sudo cp /etc/rancher/k3s/k3s.yaml ~/k3s.yaml
sudo chown "$(id -un)": ~/k3s.yaml
chmod 600 ~/k3s.yaml
export KUBECONFIG=~/k3s.yaml
k3s kubectl get nodes
```

The node must show `Ready`.

## Step 7: Put the age key in the cluster

Flux decrypts the secrets with the `sops-age` secret in the `flux-system` namespace. The key in that secret must have the name `age.agekey`.

1. Copy the age private key to the node, for example to `~/age.agekey`.
2. Make the namespace and the secret:

   ```sh
   k3s kubectl create namespace flux-system
   k3s kubectl -n flux-system create secret generic sops-age \
     --from-file=age.agekey="$HOME/age.agekey"
   ```

3. Remove the key file from the node:

   ```sh
   shred -u ~/age.agekey
   ```

Do this step before step 8. Then the first reconciliation can decrypt the secrets.

## Step 8: Bootstrap Flux

1. Install the Flux CLI. **Use the version in the line `# Flux Version:` of `clusters/staging/flux-system/gotk-components.yaml`.** The bootstrap command writes the components of its own version to `main`. An older CLI puts an older Flux in the repository.

   ```sh
   curl -s https://fluxcd.io/install.sh | sudo FLUX_VERSION=2.10.2 bash
   flux check --pre
   ```

2. Make a GitHub personal access token. A classic token needs the `repo` scope. For a fine-grained token, refer to the Flux documentation for `flux bootstrap github`.
3. Run the bootstrap:

   ```sh
   export GITHUB_TOKEN=<token>
   flux bootstrap github \
     --owner=VitoMinheere \
     --repository=homelab \
     --branch=main \
     --path=clusters/staging \
     --personal
   ```

4. Remove the token from the shell (`unset GITHUB_TOKEN`) and revoke it on GitHub.

The bootstrap makes an SSH key pair, stores it in the `flux-system` secret, and adds the public part to the repository as a read-only deploy key. Its title is `flux-system-main-flux-system-./clusters/staging`. If the repository settings show an older key with that title, delete the older key.

Flux then applies four Kustomizations: `infrastructure-controllers`, `monitoring-controllers`, `monitoring-configs` and `apps`.

```sh
flux get kustomizations --watch
```

These conditions are normal at this point:

- PostgreSQL runs, but it is empty.
- The apps that use PostgreSQL (Forgejo and others) cannot log in to the database. Their roles and databases do not exist yet.
- The self-built apps (timing-tower, ritregistratie, pr-everyday, daily-dashboard) show `ImagePullBackOff`. Their images are in the Forgejo registry, and Forgejo has no data yet.

## Step 9: Restore the data

Restore PostgreSQL first. Forgejo needs its database.

The commands below read the backups from the HDD. If the HDD is lost, use the copies on the stick: replace `/data/backup` with `/mnt/usb-backup/backup`. The stick holds the same backups as the HDD.

If the HDD is lost, also copy the media back from the stick to the new HDD:

```sh
sudo cp -a /mnt/usb-backup/media/navidrome /mnt/usb-backup/media/audiobookshelf /data/
```

The copy keeps the owners of the files. Then let Navidrome and Audiobookshelf scan their libraries again.

### PostgreSQL

The backup is a `pg_dumpall` file. It contains all roles and all databases.

```sh
zcat /data/backup/postgres/pg_dumpall-<date>.sql.gz | \
  k3s kubectl -n postgres exec -i deploy/postgres -- \
  sh -c 'psql -U "$POSTGRES_USER" -d postgres'
```

An error that says the superuser role exists already is normal.

### Forgejo

The backup is an archive of the Forgejo data volume: repositories, packages (the container registry), attachments, SSH host keys and `app.ini`.

1. Stop Flux from undoing the next step:

   ```sh
   flux suspend kustomization apps
   ```

2. Stop Forgejo:

   ```sh
   k3s kubectl -n forgejo scale deployment forgejo --replicas=0
   k3s kubectl -n forgejo wait --for=delete pod -l app=forgejo --timeout=120s
   ```

3. Find the directory of the volume and extract the archive into it:

   ```sh
   dir=$(k3s kubectl get pv \
     -o jsonpath='{.items[?(@.spec.claimRef.name=="forgejo-storage")].spec.local.path}')
   echo "$dir"
   sudo tar -C "$dir" --numeric-owner -xzf /data/backup/forgejo/forgejo-data-<date>.tar.gz
   ```

4. Start Forgejo and let Flux continue:

   ```sh
   k3s kubectl -n forgejo scale deployment forgejo --replicas=1
   flux resume kustomization apps
   ```

When Forgejo runs, the registry has its images again. The pods with `ImagePullBackOff` start by themselves after some minutes.

### Data that has no backup

| Data | Where | After a rebuild |
| --- | --- | --- |
| Wallos database | `wallos-storage` volume on the SSD | Lost. Enter the subscriptions again. |
| Linkding volume | `linkding-storage` volume on the SSD | The secret sets a database engine. If it is PostgreSQL, the bookmarks are in the PostgreSQL backup. |
| Garmin tokens | `garmin-tokens` volume on the SSD | The daily-dashboard job logs in again with the password. |
| Runner Docker caches | Two volumes on the SSD | Not needed. The runners fill them again. |
| Prometheus and Grafana data | No volume | The metrics history starts again. The dashboards come from Git. |
| Navidrome and Audiobookshelf databases | `/data` on the HDD | The `media-copy` CronJob copies them while the apps run, so the copy can be inconsistent. If it is, scan the libraries again. Users, playlists and progress are then lost. |

The `backup-copy` CronJob copies the backups from the HDD to the USB stick each night. The `media-copy` CronJob does the same for the music, the audiobooks, the books and the podcasts. The HDD and the stick are in the same node. There is no copy outside the node. A fire, a theft or a power surge can take the SSD, the HDD and the stick together. Then the PostgreSQL data, the Forgejo data and the media are lost.

## Step 10: Make sure that it works

```sh
flux get kustomizations
flux get helmreleases -A
k3s kubectl get pods -A
```

1. All Kustomizations show `Ready True`.
2. No pod stays in `CrashLoopBackOff` or `ImagePullBackOff`.
3. Forgejo shows your repositories at `http://192.168.2.24:30285`.
4. Both Forgejo runners show as online in Forgejo. Their registration is in the Forgejo database, and their tokens are in Git as SOPS secrets.
5. Run each backup job one time and look at the result:

   ```sh
   k3s kubectl -n postgres create job --from=cronjob/postgres-backup postgres-backup-manual
   k3s kubectl -n forgejo create job --from=cronjob/forgejo-backup forgejo-backup-manual
   ls -l /data/backup/postgres /data/backup/forgejo
   ```

6. When the two backup jobs are complete, run the copy to the stick one time and look at the result:

   ```sh
   k3s kubectl -n backup-copy create job --from=cronjob/backup-copy backup-copy-manual
   k3s kubectl -n backup-copy logs -f job/backup-copy-manual
   ls -l /mnt/usb-backup/backup/postgres /mnt/usb-backup/backup/forgejo
   ```

7. Run the media copy one time. On an empty stick this copies all media and can take hours:

   ```sh
   k3s kubectl -n backup-copy create job --from=cronjob/media-copy media-copy-manual
   k3s kubectl -n backup-copy logs -f job/media-copy-manual
   ```

## After each restart of k3s

- k3s writes `/etc/rancher/k3s/k3s.yaml` again at each start. Copy it to `~/k3s.yaml` again (the commands are in step 6).
- The k3s certificates are valid for 365 days. k3s renews a certificate at start when it expires in less than 120 days. A node that runs for a year without a restart of k3s loses its certificates. The certificates of this node expire on 2027-02-07.
- To renew them by hand:

  ```sh
  sudo systemctl stop k3s
  sudo k3s certificate rotate
  sudo systemctl start k3s
  ```

## Open points

These settings of the node are not recorded. `sudo` is necessary to read them. Add the results to this document.

| Setting | Command |
| --- | --- |
| The network configuration | `sudo cat /etc/netplan/50-cloud-init.yaml` |
| The SSH server settings | `sudo sshd -T \| grep -E 'passwordauthentication\|permitrootlogin'` |

The node also has the Ubuntu packages `docker.io` and `containerd`, and the Docker service runs. k3s does not use them: it has its own containerd. Their purpose is not recorded. Find out if something needs them before you install them on a new node.

import subprocess
import datetime
import sys, os, configparser, zipfile, shutil
import glob


def rm_older_than(path, days, round):
    b = os.path.expanduser(path)
    for full in os.listdir(b):
        f = os.path.join(b, full)
        file_mtime = datetime.datetime.fromtimestamp(os.path.getmtime(f))
        max_mtime = datetime.datetime.now() - datetime.timedelta(days=days)

        if file_mtime < max_mtime:
            print(f"\tRemove {round} backups older than {days} days.")
            print(f"\t\t|-> Files to be removed: {f}")
            os.remove(f)


def zip_file(input_file, zipped_output_file, filename_in_zip):
    zipfile.ZipFile(
        zipped_output_file,
        "w",
        zipfile.ZIP_DEFLATED,
    ).write(input_file, filename_in_zip)


def unzip_file(zipped_file, tmp_folder):
    with zipfile.ZipFile(zipped_file, "r") as zip_ref:
        zip_ref.extractall(tmp_folder)
        file_name = zip_ref.namelist()[0]
        extracted_file_path = os.path.join(tmp_folder, file_name)

    return extracted_file_path


def backup_mysql_database(host, port, username, password, database, parameters):
    # Check if the backup directory exists
    if not os.path.exists(f"{backup_path}/daily/{database}"):
        os.makedirs(f"{backup_path}/daily/{database}", exist_ok=True)

    print("\tCreate daily backup file")
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    dump_command = [
        "mariadb-dump",
        "-x",
        "-e",
        f"--default-character-set={charset}",
        f"--host={host}",
        f"--port={port}",
        "-u",
        f"{username}",
        f"-p{password}",
        "--databases",
        f"{database}",
    ]
    dump_command += parameters

    dump_process = subprocess.Popen(
        dump_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )

    zipped_output_file = f"{backup_path}/daily/{database}/{database}_{timestamp}.zip"
    filename_in_zip = f"{database}_{timestamp}.sql"

    try:
        with zipfile.ZipFile(
            zipped_output_file,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            allowZip64=True,
        ) as zf:
            with zf.open(filename_in_zip, mode="w", force_zip64=True) as zip_eintrag:
                shutil.copyfileobj(dump_process.stdout, zip_eintrag)

        _, stderr = dump_process.communicate()
        if dump_process.returncode != 0:
            raise RuntimeError(f"{stderr.decode('utf-8', errors='replace')}")

    except Exception as e:
        dump_process.kill()
        print(f"An exception occurred: {e}")

    rm_older_than(f"{backup_path}/daily/{database}", 7, "daily")


def Weekly_rotate(date, database):
    Weekly_rotate = int(config["Sonstiges"]["Weekly_rotate"])
    dayofWeek = date.weekday()
    Weekly_Path = f"{backup_path}/weekly/{database}"
    latest_file = find_latest_file(f"{backup_path}/daily/{database}")
    timestamp = datetime.datetime.now().strftime("_week.%W.%Y-%m-%d_%Hh%Mm")

    if Weekly_rotate == dayofWeek:
        if not os.path.exists(f"{Weekly_Path}"):
            os.makedirs(f"{Weekly_Path}", exist_ok=True)

        file_to_copy = unzip_file(latest_file, "tmp/weekly")
        zipped_output_file = (
            f"{backup_path}/weekly/{database}/{database}{timestamp}.zip"
        )

        zip_file(file_to_copy, zipped_output_file, f"{database}{timestamp}.sql")

        rm_older_than(f"{backup_path}/weekly/{database}", 28, "weekly")


def Monthly_rotate(date, database):
    Monthly_rotate = int(config["Sonstiges"]["monthly_rotate"])
    dayoftoday = date.day
    Monthly_Path = f"{backup_path}/monthly/{database}"
    latest_file = find_latest_file(f"{backup_path}/weekly/{database}")
    timestamp = datetime.datetime.now().strftime("_%Y-%m-%d_%Hh%Mm")

    if Monthly_rotate == dayoftoday:
        if not os.path.exists(f"{Monthly_Path}"):
            os.makedirs(f"{Monthly_Path}", exist_ok=True)

        file_to_copy = unzip_file(latest_file, "tmp/monthly")
        zipped_output_file = (
            f"{backup_path}/monthly/{database}/{database}{timestamp}.zip"
        )

        zip_file(file_to_copy, zipped_output_file, f"{database}{timestamp}.sql")
        shutil.copy2(
            latest_file,
            f"{backup_path}/monthly/{database}/{database}{timestamp}.zip",
        )
        rm_older_than(f"{backup_path}/monthly/{database}", 365, "monthly")


def find_latest_file(directory):
    list_of_files = glob.glob(os.path.join(directory, "*"))
    if not list_of_files:
        return None

    latest_file = max(list_of_files, key=os.path.getmtime)
    return latest_file


script_path = os.path.dirname(__file__)

config = configparser.ConfigParser()
config.sections()
config.read(f"{script_path}/config.ini")
config.sections()

source_host = config["SourceDB"]["host"]
source_port = config["SourceDB"]["port"]
source_username = config["SourceDB"]["username"]
source_password = config["SourceDB"]["password"]
backup_path = config["Sonstiges"]["backup_path"]
parameters = config["Sonstiges"]["parameters"].split(" ")
charset = config["Sonstiges"]["charset_for_dump"]
excluded_dbs = config["Sonstiges"]["excluded_dbs"].split()
exclude_test_DBs = config["Sonstiges"]["exclude_Test_DBs"]
today = datetime.date.today()
Backup_single_DB = False

all_databases_cmd = f"mariadb -sN --host={source_host} --port={source_port} --user={source_username} --password='{source_password}' -e \"show databases;\""
all_databases_output = []

if len(sys.argv) >= 2:
    Arg_SingleDB = sys.argv[1]
    all_databases_output.append(Arg_SingleDB.replace("--singleDB=", ""))
    Backup_single_DB = True
else:
    all_databases_output = (
        subprocess.check_output(all_databases_cmd, shell=True)
        .decode(sys.stdout.encoding)
        .strip()
        .split()
    )

for db in all_databases_output:
    try:
        if db in excluded_dbs and Backup_single_DB == False:
            continue

        if (
            exclude_test_DBs
            and (db.endswith("_Test") or db.endswith("_test"))
            and Backup_single_DB == False
        ):
            continue

        print(f"Current DB: {db}")
        backup_mysql_database(
            source_host, source_port, source_username, source_password, db, parameters
        )

        Weekly_rotate(today, db)
        Monthly_rotate(today, db)
    except Exception as error:
        print("An exception occurred:", error)

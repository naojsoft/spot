from datetime import UTC
import webbrowser

import numpy as np
from dateutil.parser import parse as parse_date
from astropy.time import Time
from astropy.table import Table
import astropy.units as u

from ginga.util import wcs
from ginga.misc import Bunch

from spot.util.calcpos import Body, SSBody, get_ssbodies

try:
    from oscript.util import ope
    have_oscript = True
except ImportError:
    have_oscript = False

# see get_ss_target()
_ss_targets = None


class TargetMixin:

    def __init__(self, category=None):
        self.category = category
        self.metadata = None

    def set(self, **kwargs):
        if self.metadata is None:
            self.metadata = Bunch.Bunch()
        self.metadata.update(kwargs)

    def get(self, *args):
        if len(args) not in [1, 2]:
            raise RuntimeError("Wrong number of parameters to get()")
        elif len(args) == 1:
            key = args[0]
            if self.metadata is None:
                return KeyError(key)
            return self.metadata[key]

        key, val = args
        if self.metadata is None:
            return val
        return self.metadata.get(key, val)

    def __getitem__(self, key):
        if self.metadata is None:
            raise KeyError(key)
        return self.metadata[key]

    def __setitem__(self, key, value):
        if self.metadata is None:
            self.metadata = Bunch.Bunch()
        self.metadata[key] = value

    def __delitem__(self, key):
        if self.metadata is None or key not in self.metadata:
            raise KeyError(key)
        del self.metadata[key]


class Target(TargetMixin, Body):

    def __init__(self, name=None, ra=None, dec=None, equinox=2000.0,
                 comment='', category=None, pmra=None, pmdec=None):
        TargetMixin.__init__(self, category=category)
        Body.__init__(self, name, ra, dec, equinox, comment=comment,
                      pmra=pmra, pmdec=pmdec)

    def import_record(self, rec):
        self.name = rec['Name']
        self.ra, self.dec, self.equinox = normalize_ra_dec_equinox(rec['RA'],
                                                                   rec['DEC'],
                                                                   rec['Equinox'])
        if 'pmRA' in rec:
            self.pmra = rec['pmRA']
        if 'pmDEC' in rec:
            self.pmdec = rec['pmDEC']
        self.comment = rec.get('Comment', '').strip()


class NSTarget(TargetMixin, SSBody):

    def __init__(self, name=None, body=None, comment='', category=None):
        TargetMixin.__init__(self, category=category)
        SSBody.__init__(self, name, body)
        self.comment = comment


def normalize_ra_dec_equinox(ra, dec, eq):
    if ra is None:
        ra_deg = None
    elif isinstance(ra, float):
        ra_deg = ra
    elif isinstance(ra, str):
        ra = ra.strip()
        if len(ra) == 0:
            ra_deg = None
        elif ':' in ra:
            # read as sexigesimal hours
            ra_deg = wcs.hmsStrToDeg(ra)
        else:
            if '.' in ra:
                l, r = ra.split('.')
            else:
                l = ra
            if len(l) > 4:
                if not have_oscript:
                    raise ValueError("RA appears to be in funky SOSS format; please install 'oscript' to parse these values")
                ra_deg = ope.funkyHMStoDeg(ra)
            else:
                ra_deg = float(ra)
    else:
        raise ValueError(f"don't understand format/type of 'RA': {ra}")

    if dec is None:
        dec_deg = None
    elif isinstance(dec, float):
        dec_deg = dec
    elif isinstance(dec, str):
        dec = dec.strip()
        if len(dec) == 0:
            dec_deg = None
        elif ':' in dec:
            # read as sexigesimal hours
            dec_deg = wcs.dmsStrToDeg(dec)
        else:
            if '.' in dec:
                l, r = dec.split('.')
            else:
                l = dec
            if len(l) > 4:
                if not have_oscript:
                    raise ValueError("DEC appears to be in funky SOSS format; please install 'oscript' to parse these values")
                dec_deg = ope.funkyDMStoDeg(dec)
            else:
                dec_deg = float(dec)
    else:
        raise ValueError(f"don't understand format/type of 'DEC': {dec}")

    if eq is None:
        equinox = 2000.0
    elif isinstance(eq, (float, int)):
        equinox = float(eq)
    elif isinstance(eq, str):
        eq = eq.strip().upper()
        if len(eq) == 0:
            equinox = 2000.0
        elif eq[0] in ('B', 'J'):
            equinox = float(eq[1:])
        else:
            equinox = float(eq)
    else:
        raise ValueError(f"don't understand format/type of 'EQ': {eq}")

    return (ra_deg, dec_deg, equinox)


def get_closest_ra_dec(dt, track_tbl):

    # find closest time to current one. `idx` will be the index of the value
    # just greater than the value we are passing
    dt_jd = Time(dt).jd
    idx = np.searchsorted(track_tbl['datetime_jd'], dt_jd, side='left')
    if idx == 0:
        # time is before our non-sidereal track starts
        return (False, track_tbl['RA'][0], track_tbl['DEC'][0])
    if idx == len(track_tbl):
        # time is after our non-sidereal track stops
        return (False, track_tbl['RA'][-1], track_tbl['DEC'][-1])

    # interpolate between the two closest dates to find the percentage
    # difference
    jd = track_tbl['datetime_jd']
    pct = (dt_jd - jd[idx - 1]) / (jd[idx] - jd[idx - 1])

    ra, dec = track_tbl['RA'], track_tbl['DEC']
    ra_deg = ra[idx - 1] + (ra[idx] - ra[idx - 1]) * pct
    dec_deg = dec[idx - 1] + (dec[idx] - dec[idx - 1]) * pct
    return (True, ra_deg, dec_deg)


def update_nonsidereal_targets(targets, dt):
    changed = False
    dt_utc = dt.astimezone(UTC)
    for target in targets:
        track_tbl = target.get('track', None)
        if track_tbl is None:
            raise ValueError("nonsidereal target does not contain a tracking table")

        valid, ra_deg, dec_deg = get_closest_ra_dec(dt_utc, track_tbl)
        if (not np.isclose(ra_deg, target.ra, rtol=1e-10) or
            not np.isclose(dec_deg, target.dec, rtol=1e-10)):
            changed = True
            target.ra, target.dec = ra_deg, dec_deg
        if not valid:
            # Time is outside of our tracking range. Indicate this by
            # changing the color of the target
            target.set(color='orangered')
        else:
            target.set(color='cyan')
    return changed


def load_jplephem_target(eph_path, dt=None):
    from Gen2.astro.jplHorizonsIF import JPLHorizonsEphem
    with open(eph_path, 'r') as eph_f:
        buf = eph_f.read()
        eph = JPLHorizonsEphem(buf)

    hist = eph.trackInfo['timeHistory']
    dts = np.array([tup[0].replace(tzinfo=UTC) for tup in hist])
    dt_jds = Time(dts).jd
    ras = np.array([tup[1] for tup in hist])
    decs = np.array([tup[2] for tup in hist])
    tbl = Table(data=[dt_jds, dts, ras, decs],
                names=['datetime_jd', 'DateTime', 'RA', 'DEC'])

    # TODO: proper name
    name = "Target"
    target = Target(name=name, ra=ras[0], dec=decs[0], equinox=2000.0,
                    category=eph_path)
    target.set(color='cyan', nonsidereal=True, track=tbl)

    if dt is not None:
        update_nonsidereal_targets([target], dt)
    return target


class HorizonsQuery:
    """Build a JPL Horizons OBSERVER ephemeris query and parse the result.

    This is a small stand-in for ``astroquery.jplhorizons`` covering only
    the quantities SPOT needs (datetime, RA, DEC, range) by talking to the
    documented Horizons HTTP API directly.  Because the HTTP *transport* is
    supplied by the caller (e.g. Ginga's ``fetch_url``), the same query
    works natively and in-situ in the browser (where it can be routed
    through a CORS proxy and astroquery cannot run).

    Parameters
    ----------
    name : str
        Target id / designation (Horizons ``COMMAND``).
    location : dict
        ``dict(lat=<Quantity deg>, lon=<Quantity deg>, elevation=<Quantity m>)``
        -- same form accepted by ``astroquery.jplhorizons.Horizons``.
    epochs : dict
        ``dict(start=<str>, stop=<str>, step=<str>)`` time specification.
    """

    api_url = "https://ssd.jpl.nasa.gov/api/horizons.api"

    def __init__(self, name, location, epochs):
        self.name = name
        self.location = location
        self.epochs = epochs

    def make_url(self):
        from urllib.parse import urlencode, quote
        lon_deg = self.location['lon'].to_value(u.deg)
        lat_deg = self.location['lat'].to_value(u.deg)
        elev_km = self.location['elevation'].to_value(u.km)

        # String values are wrapped in single quotes per the Horizons API.
        # QUANTITIES '1,20' -> astrometric RA/DEC (matches astroquery's
        # default RA/DEC) + range/range-rate (delta).  ANG_FORMAT=DEG and
        # CSV_FORMAT=YES make the output decimal-degree and comma-delimited
        # so it parses deterministically.
        params = {
            'format': 'text',
            'COMMAND': "'%s'" % (self.name,),
            'EPHEM_TYPE': 'OBSERVER',
            'CENTER': "'coord@399'",
            'COORD_TYPE': 'GEODETIC',
            'SITE_COORD': "'%.8f,%.8f,%.6f'" % (lon_deg, lat_deg, elev_km),
            'START_TIME': "'%s'" % (self.epochs['start'],),
            'STOP_TIME': "'%s'" % (self.epochs['stop'],),
            'STEP_SIZE': "'%s'" % (self.epochs['step'],),
            'QUANTITIES': "'1,20'",
            'ANG_FORMAT': 'DEG',
            'CSV_FORMAT': 'YES',
        }
        return self.api_url + '?' + urlencode(params, quote_via=quote)

    def parse(self, data):
        """Parse a Horizons response into an astropy Table with columns
        ``datetime_jd``, ``RA``, ``DEC`` and ``delta`` (the subset consumed
        by `make_jplhorizons_target`).

        *data* may be ``bytes`` (the in-situ fetch returns bytes) or ``str``.
        """
        if isinstance(data, (bytes, bytearray, memoryview)):
            data = bytes(data).decode('utf-8', errors='replace')

        # the ephemeris rows live between the $$SOE / $$EOE markers
        try:
            block = data.split('$$SOE', 1)[1].split('$$EOE', 1)[0]
        except IndexError:
            # surface Horizons' own message (e.g. ambiguous/unknown target)
            raise ValueError("No ephemeris returned by Horizons: %s" %
                             (data.strip()[:400],))

        dts, ras, decs, deltas = [], [], [], []
        for line in block.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            fields = [f.strip() for f in line.split(',')]
            # OBSERVER CSV columns for QUANTITIES='1,20':
            #   0 date  1 solar-flag  2 lunar-flag  3 RA(deg)  4 DEC(deg)
            #   5 delta(AU)  6 deldot(km/s)
            if len(fields) < 6:
                continue
            dt = parse_date(fields[0])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            dts.append(dt)
            ras.append(float(fields[3]))
            decs.append(float(fields[4]))
            deltas.append(float(fields[5]))

        if len(dts) == 0:
            raise ValueError("Horizons ephemeris was empty")

        jds = Time(dts, scale='utc').jd
        return Table(data=[np.asarray(jds), np.asarray(ras),
                           np.asarray(decs), np.asarray(deltas)],
                     names=['datetime_jd', 'RA', 'DEC', 'delta'])


def make_jplhorizons_target(name, eph_table, dt=None, category='Non-sidereal'):
    """Make a non-sidereal target from a JPL Horizons ephemeris from
    astroquery.
    """

    dt_jds = Time(eph_table['datetime_jd'], format='jd', scale='utc')
    dts = np.array([t_jd.datetime.replace(tzinfo=UTC) for t_jd in dt_jds])
    dt_jds = dt_jds.value
    ras = eph_table['RA']
    decs = eph_table['DEC']
    deltas = eph_table['delta']
    tbl = Table(data=[dt_jds, dts, ras, decs, deltas],
                names=['datetime_jd', 'DateTime', 'RA', 'DEC', 'delta'])

    target = Target(name=name, ra=ras[0], dec=decs[0], equinox=2000.0,
                    category=category)
    target.set(color='cyan', nonsidereal=True, track=tbl)

    if dt is not None:
        update_nonsidereal_targets([target], dt)
    return target


def get_nstarget(lookup_name, myname=None):
    if myname is None:
        myname = lookup_name
    ssbodies = get_ssbodies()
    return NSTarget(myname, ssbodies[lookup_name.lower()])


def get_ss_target(name):
    global _ss_targets
    if _ss_targets is None:
        ssbodies = get_ssbodies()
        _ss_targets = Bunch.Bunch(Moon=NSTarget('Moon', ssbodies['moon']),
                                  Sun=NSTarget('Sun', ssbodies['sun']),
                                  Mercury=NSTarget('Mercury',
                                                   ssbodies['mercury']),
                                  Venus=NSTarget('Venus', ssbodies['venus']),
                                  Mars=NSTarget('Mars', ssbodies['mars']),
                                  Jupiter=NSTarget('Jupiter',
                                                   ssbodies['jupiter barycenter']),
                                  Saturn=NSTarget('Saturn',
                                                  ssbodies['saturn barycenter']),
                                  Uranus=NSTarget('Uranus',
                                                  ssbodies['uranus barycenter']),
                                  Neptune=NSTarget('Neptune',
                                                   ssbodies['neptune barycenter']),
                                  Pluto=NSTarget('Pluto',
                                                 ssbodies['pluto barycenter']))
    return _ss_targets[name]


######
### Support for looking up information about a target in a web browser
######

__simbad_browse_query = "http://{host:s}/simbad/sim-coo?CooDefinedFrames=none&CooEquinox={equinox:d}&Coord={ra_hr:d}%20{ra_min:d}%20{ra_sec:.2f}%20{dec_sign:1s}{dec_deg:d}%20{dec_min:d}%20{dec_sec:.2f}&submit=submit%20query&Radius.unit=arcmin&CooEqui={equinox:d}&CooFrame=FK5&Radius={radius_amin:d}&output.format=HTML"

__ned_browse_query = "http://{host:s}/cgi-bin/nph-objsearch?search_type=Near+Position+Search&in_csys=Equatorial&in_equinox=J{equinox:d}&lon={ra_hr:d}%3A{ra_min:d}%3A{ra_sec:.2f}&lat={dec_sign:s}{dec_deg:d}%3A{dec_min:d}%3A{dec_sec:.2f}&radius={radius_amin:d}&hconst=73&omegam=0.27&omegav=0.73&corr_z=1&z_constraint=Unconstrained&z_value1=&z_value2=&z_unit=z&ot_include=ANY&nmp_op=ANY&out_csys=Equatorial&out_equinox=J{equinox:d}&obj_sort=Distance+to+search+center&of=pre_text&zv_breaker=30000.0&list_limit=5&img_stamp=YES"

browse_dct = {
    'SIMBAD': {'host': 'simbad.u-strasbg.fr', 'query': __simbad_browse_query},
    'NED': {'host': 'ned.ipac.caltech.edu', 'query': __ned_browse_query},
}


def get_browse_service_names():
    return list(browse_dct.keys())


def get_browse_url(tgt, service):
    ra_hr, ra_min, ra_sec = wcs.degToHms(tgt.ra)
    dec_sign, dec_deg, dec_min, dec_sec = wcs.degToDms(tgt.dec)
    dec_sign = '-' if dec_sign < 0 else '+'
    equinox = int(tgt.equinox)

    service_dct = browse_dct[service]

    query_dct = dict(ra_hr=ra_hr, ra_min=ra_min, ra_sec=ra_sec,
                     dec_sign=dec_sign, dec_deg=dec_deg, dec_min=dec_min,
                     dec_sec=dec_sec, radius_amin=2, equinox=equinox,
                     host=service_dct['host'])
    url = service_dct['query'].format(**query_dct)
    return url


browsers = ['firefox', 'chromium', 'chrome', 'safari', 'opera', 'windows-default', 'macosx']


def prm_files_first(files, key=str):
    """Return the list of `files` with the PRM files moved to the front, and
    the order otherwise unchanged.  An OPE file can refer to a PRM file, which
    has to be loaded by then.

    `key` is a function that gives the file name of an item of `files`.
    """
    return sorted(files,
                  key=lambda f: not key(f).strip().lower().endswith('.prm'))


def browse_url(logger, url):
    controller = None
    for name in browsers:
        try:
            controller = webbrowser.get(using=name)

        except webbrowser.Error:
            continue

        logger.info(f"found browser '{name}'; trying to open url: {url}")
        try:
            res = controller.open_new_tab(url)
            if res:
                # <-- success
                return

        except webbrowser.Error:
            continue

    logger.error("could not successfully invoke a web browser")

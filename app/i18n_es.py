"""The site in Spanish (Castilian, as written in Madrid): English text -> Spanish text.

Keys are the English exactly as the app writes it; the {placeholders} must match. Spanish
spelling for numbers: decimal comma, a space before %, "57.º". tests/test_i18n.py checks that
every sentence in the app is here.
"""

ES: dict[str, str] = {
    # --- words used everywhere ------------------------------------------------------------
    " and ": " y ",
    "Today": "Hoy",
    "Tomorrow": "Mañana",
    "Yesterday": "Ayer",
    "Madrid air": "Aire de Madrid",
    "How clean is Madrid's air?": "¿Cómo está el aire de Madrid?",
    "How it works": "Cómo funciona",
    "Language": "Idioma",
    "station": "estación",
    "stations": "estaciones",
    "Station": "Estación",
    "neighbourhood": "barrio",
    "neighbourhoods": "barrios",
    "roadside": "de tráfico",
    "Roadside": "Junto al tráfico",
    "Roadside station": "Estación de tráfico",
    "Away from traffic": "Lejos del tráfico",
    "Average": "Media",
    "City average": "Media de la ciudad",
    "city average": "media de la ciudad",
    "{n} of {total}": "{n} de {total}",
    "of {total}": "de {total}",
    "Year": "Año",
    "Play": "Reproducir",
    "Pause": "Pausa",

    # --- tabs -----------------------------------------------------------------------------
    "Map": "Mapa",
    "Trends": "Tendencias",
    "Insights": "Claves",
    "Ask": "Pregunta",

    # --- limits ---------------------------------------------------------------------------
    "EU limit": "Límite de la UE",
    "2030 limit": "Límite de 2030",
    "WHO guideline": "Guía de la OMS",
    "the EU limit": "el límite de la UE",
    "the 2030 limit": "el límite de 2030",
    "the WHO guideline": "la guía de la OMS",
    "WHO daily": "OMS diaria",
    "EU daily limit": "Límite diario de la UE",
    "WHO guideline met": "Guía OMS cumplida",
    "Within the EU limit": "Dentro del límite de la UE",
    "Above the EU limit": "Por encima del límite de la UE",
    "2030 limit met": "Límite 2030 cumplido",
    "Today's limit met": "Límite actual cumplido",
    "Above the limit": "Por encima del límite",

    # --- how a day's air reads ------------------------------------------------------------
    "Clean": "Limpio",
    "Moderate": "Moderado",
    "Polluted": "Contaminado",
    "within the WHO daily guideline ({who} µg/m³)":
        "dentro de la guía diaria de la OMS ({who} µg/m³)",
    "above the WHO guideline, within the EU daily limit ({eu})":
        "por encima de la guía de la OMS, dentro del límite diario de la UE ({eu})",
    "above the EU daily limit ({eu} µg/m³)": "por encima del límite diario de la UE ({eu} µg/m³)",
    "About an average day.": "Un día bastante normal.",
    "Higher than an average day because of {up}.": "Más alto que un día normal, por {up}.",
    "Higher than an average day because of {up}, despite {down}.":
        "Más alto que un día normal por {up}, pese a {down}.",
    "Lower than an average day thanks to {down}.": "Más bajo que un día normal gracias a {down}.",
    "Lower than an average day thanks to {down}, despite {up}.":
        "Más bajo que un día normal gracias a {down}, pese a {up}.",
    # what moves a forecast (up, then down)
    "pollution already in the air": "la contaminación que ya hay en el aire",
    "cleaner air yesterday": "el aire más limpio de ayer",
    "little wind": "el poco viento",
    "wind": "el viento",
    "a low lid of air over the city": "un techo de aire bajo sobre la ciudad",
    "air mixing high": "un aire que se mezcla en altura",
    "cold weather": "el frío",
    "mild weather": "el tiempo templado",
    "dry weather": "el tiempo seco",
    "the rain": "la lluvia",
    "high pressure": "las altas presiones",
    "low pressure": "las bajas presiones",
    "a working day": "ser día laborable",
    "the weekend or a holiday": "ser fin de semana o festivo",

    # --- the bar at the top ---------------------------------------------------------------
    "Madrid's skyline. The haze behind it follows each day's NO₂ forecast.":
        "El perfil de Madrid. La bruma que tiene detrás sigue la previsión de NO₂ de cada día.",
    "Today's forecast: <b>{v} µg/m³</b> of NO₂, {meaning}. The haze behind the skyline follows it.":
        "Previsión para hoy: <b>{v} µg/m³</b> de NO₂, {meaning}. La bruma tras el perfil de la "
        "ciudad la sigue.",

    # --- Today ----------------------------------------------------------------------------
    "Today's forecast is <strong>{word}</strong>.": "Previsión para hoy: aire <strong>{word}</strong>.",
    "{when}'s forecast is <strong>{word}</strong>.":
        "Previsión para {when}: aire <strong>{word}</strong>.",
    "It's made every night from yesterday's measurements and ECMWF's weather forecast.":
        "Se calcula cada noche con las mediciones de ayer y la previsión meteorológica del ECMWF.",
    "Tonight's forecast hasn't been made yet.": "La previsión de esta noche aún no está hecha.",
    "This forecast is from {date}; the nightly update hasn't run since.":
        "Esta previsión es del {date}; la actualización nocturna no se ha ejecutado desde entonces.",
    "Sunny": "Soleado",
    "Sun and cloud": "Sol y nubes",
    "Cloudy": "Nublado",
    "Rain": "Lluvia",
    "Showers": "Chubascos",
    "and hazy": "y con boina",
    "likely <strong>{lo}</strong> to <strong>{hi}</strong>":
        "probablemente entre <strong>{lo}</strong> y <strong>{hi}</strong>",
    "<strong>{n} of {total}</strong> stations above the EU daily limit":
        "<strong>{n} de {total}</strong> estaciones por encima del límite diario de la UE",
    "The sky, hour by hour": "El cielo, hora a hora",
    "Fumes stay in the layer of air that mixes, shaded here in the colour of the day's air. "
    "Tonight it sinks to about {m} m, below the Cuatro Torres; by day the sun lifts it.":
        "Los humos se quedan en la capa de aire que se mezcla, sombreada aquí con el color del "
        "aire del día. Esta noche baja hasta unos {m} m, por debajo de las Cuatro Torres; de día "
        "el sol la levanta.",
    "Weather and mixing height, hour by hour, {start} to {end}":
        "Tiempo y altura de mezcla, hora a hora, del {start} al {end}",
    "The cloud band thickens as the sky clouds over. Temperature in °C; rain in mm for each hour "
    "(under 2 mm is light rain); arrows show where the wind blows, in km/h. Tap or hover any hour "
    "for its numbers.":
        "La franja de nubes engorda a medida que se cubre el cielo. Temperatura en °C; lluvia en "
        "mm por hora (menos de 2 mm es lluvia débil); las flechas señalan hacia dónde sopla el "
        "viento, en km/h. Toca o pasa el ratón por cualquier hora para ver sus datos.",
    "Your street": "Tu calle",
    "Type an address or a neighbourhood: the air near it today, and how it usually compares.":
        "Escribe una dirección o un barrio: el aire que tiene cerca hoy, y cómo suele quedar "
        "frente al resto.",
    "e.g. Calle de Alcalá 120, or Goya": "p. ej. Calle de Alcalá 120, o Goya",
    "Did you mean": "Quizá buscabas",
    "Nothing in Madrid matches that. Try a street name as it's signposted.":
        "No hay nada en Madrid con ese nombre. Prueba con el nombre de la calle tal como aparece "
        "en la placa.",
    "That address is outside the mapped neighbourhoods.":
        "Esa dirección está fuera de los barrios del mapa.",
    "See it on the map": "Verlo en el mapa",
    "<b>{label}</b> is in": "<b>{label}</b> está en",
    "Today at {station}{road}, {km} km away": "Hoy en {station}{road}, a {km} km",
    "to the nearest station, {station}{road}": "a la estación más cercana, {station}{road}",
    "Average in {name}, {year}": "Media en {name}, {year}",
    "cleanest neighbourhood in the city": "barrio más limpio de la ciudad",
    "Every station": "Todas las estaciones",
    "Each dot is a monitoring station, placed by its forecast. Switch the day to watch them move.":
        "Cada punto es una estación de medición, colocada según su previsión. Cambia de día "
        "para verlas moverse.",
    "In blue: <strong>{station}</strong>, the station nearest {where} ({km} km).":
        "En azul: <strong>{station}</strong>, la estación más cercana a {where} ({km} km).",
    "Station by station, with ranges": "Estación a estación, con márgenes",
    "Bars are the forecast; whiskers the range it fell within 8 times in 10 when tested on past "
    "years. Roadside stations sit next to traffic and read higher than the streets around them.":
        "Las barras son la previsión; los bigotes, el margen en el que cayó 8 de cada 10 veces al "
        "probarla con años anteriores. Las estaciones de tráfico están pegadas a la calzada y "
        "marcan más que las calles de su alrededor.",
    "How good is the forecast?": "¿Cómo de buena es la previsión?",
    'Live, over {days} days since {since}: off by <strong>{mae} µg/m³</strong> on average, against '
    '{pers} for "same as yesterday".':
        "En directo, en {days} días desde el {since}: falla de media en <strong>{mae} µg/m³</strong>, "
        "frente a {pers} si se dice «igual que ayer».",
    "Every forecast is kept and scored against what the stations then measure; the live record "
    "appears after a few days.":
        "Cada previsión se guarda y se compara con lo que luego miden las estaciones; el historial "
        "en directo aparece al cabo de unos días.",
    'Tested on {first} to {last}, each year predicted by a model that never saw it: off by '
    '<strong>{mae1} µg/m³</strong> on average for today and {mae2} for tomorrow, {skill} better '
    'than "same as yesterday". It caught {recall} of days above the EU daily limit. That test used '
    "the weather that happened; live forecasts carry the weather forecast's own errors too.":
        "Probada de {first} a {last}, cada año predicho por un modelo que no lo había visto: falla "
        "de media en <strong>{mae1} µg/m³</strong> para hoy y en {mae2} para mañana, un {skill} "
        "mejor que decir «igual que ayer». Detectó el {recall} de los días por encima del límite "
        "diario de la UE. Esa prueba usó el tiempo que hizo de verdad; las previsiones en directo "
        "arrastran además los errores de la previsión meteorológica.",
    "With the weather": "Con el tiempo",
    "Without the weather": "Sin el tiempo",
    "Same as yesterday": "Igual que ayer",
    "Average error, µg/m³": "Error medio, µg/m³",

    # --- the weather tiles ----------------------------------------------------------------
    "Lid of air": "Techo del aire",
    "Air mixes up to {m} metres on average": "El aire se mezcla hasta {m} metros de media",
    "Below the tops of the Cuatro Torres: fumes stay near the street":
        "Por debajo de lo alto de las Cuatro Torres: los humos se quedan a ras de calle",
    "Above the Cuatro Torres: fumes spread up and thin out":
        "Por encima de las Cuatro Torres: los humos suben y se diluyen",
    ", very low for {month}": ", muy bajo para {month}",
    ", high for {month}": ", alto para {month}",
    "Wind": "Viento",
    "Wind from the {where}": "Viento del {where}",
    "From the {where}": "Del {where}",
    "up to {n}": "hasta {n}",
    ", very calm for {month}": ", muy en calma para {month}",
    ", windy for {month}": ", con mucho viento para {month}",
    "Temperature": "Temperatura",
    "{lo} to {hi}": "{lo} a {hi}",
    "Temperature range": "Rango de temperatura",
    "Temperature through the day": "La temperatura a lo largo del día",
    "Coldest around {cold}, warmest around {warm}.":
        "Mínima hacia las {cold}, máxima hacia las {warm}.",
    "Dry": "Seco",
    "No rain expected.": "No se espera lluvia.",
    "Over {n} h.": "Durante {n} h.",
    "Over {n} h, heaviest around {when}. Rain washes NO₂ out.":
        "Durante {n} h, con más fuerza hacia las {when}. La lluvia arrastra el NO₂.",
    "Rain hour by hour": "Lluvia hora a hora",
    "Sky": "Cielo",
    "{pct}<small>% cloud</small>": "{pct}<small> % de nubes</small>",
    "Clearest around {when}. Humidity {rh}%.": "Más despejado hacia las {when}. Humedad del {rh} %.",
    "Cloud cover hour by hour": "Nubosidad hora a hora",
    "Daylight": "Luz del día",
    "Sunrise to sunset.": "Del amanecer a la puesta de sol.",
    "The sun rises at {time}.": "El sol sale a las {time}.",
    "The sun set at {time}.": "El sol se puso a las {time}.",
    "The sun sets at {time}.": "El sol se pone a las {time}.",
    "Sunrise {rise}, sunset {set}": "Amanecer a las {rise}, puesta de sol a las {set}",

    # --- the hourly sky -------------------------------------------------------------------
    "N NE E SE S SW W NW": "norte noreste este sureste sur suroeste oeste noroeste",
    "clear": "despejado",
    "some cloud": "algunas nubes",
    "cloudy": "nuboso",
    "overcast": "cubierto",
    "Now": "Ahora",
    "cloud": "nubes",
    "rain": "lluvia",
    "No rain": "Sin lluvia",
    "No rain in these two days": "Sin lluvia en estos dos días",
    "Wind {w} km/h from the {dir}": "Viento de {w} km/h del {dir}",
    "Air mixes up to <b>{m} m</b>": "El aire se mezcla hasta <b>{m} m</b>",
    "{word} rain, <b>{mm} mm</b>": "Lluvia {word}, <b>{mm} mm</b>",
    ", cloud {c}%": ", nubes {c} %",

    # --- Map ------------------------------------------------------------------------------
    "Every neighbourhood": "Todos los barrios",
    "Estimated NO₂ in each of Madrid's 128 neighbourhoods, from the city's monitoring stations. "
    "Tap one, or search a street.":
        "El NO₂ estimado en cada uno de los 128 barrios de Madrid, a partir de las estaciones de "
        "medición de la ciudad. Toca uno o busca una calle.",
    "The neighbourhood estimates haven't been built yet.":
        "Las estimaciones por barrio aún no se han calculado.",
    "Search a street or neighbourhood": "Busca una calle o un barrio",
    "Yearly average": "Media anual",
    "Map of Madrid neighbourhoods": "Mapa de los barrios de Madrid",
    "Barajas airport": "Aeropuerto",
    "Whole city": "Toda la ciudad",
    "Click a neighbourhood": "Haz clic en un barrio",
    "Tap a neighbourhood": "Toca un barrio",
    "Measured in {year}": "Medido en {year}",
    ", by a busy road": ", junto a una calle con mucho tráfico",
    "Forecast for {when}": "Previsión para {when}",
    "likely {lo} to {hi}": "probablemente entre {lo} y {hi}",
    "Within the WHO guideline ({who}).": "Dentro de la guía de la OMS ({who}).",
    "Above the EU limit that applies from 2030 ({eu}).":
        "Por encima del límite de la UE que se aplica desde 2030 ({eu}).",
    "Probably above the 2030 limit ({eu}); the range reaches below it.":
        "Probablemente por encima del límite de 2030 ({eu}); el margen llega por debajo.",
    "Probably within the 2030 limit ({eu}); the range reaches above it.":
        "Probablemente dentro del límite de 2030 ({eu}); el margen llega por encima.",
    "Within the EU limit that applies from 2030 ({eu}).":
        "Dentro del límite de la UE que se aplica desde 2030 ({eu}).",
    "It rises by about <strong>{per_km} µg/m³</strong> for every kilometre towards the {towards}.":
        "Sube unos <strong>{per_km} µg/m³</strong> por cada kilómetro hacia el {towards}.",
    "From <strong>{lo}</strong> in {lo_name} to <strong>{hi}</strong> µg/m³ in {hi_name}.":
        "De <strong>{lo}</strong> en {lo_name} a <strong>{hi}</strong> µg/m³ en {hi_name}.",
    "<strong>{n} of {total}</strong> neighbourhoods are within the EU limit that applies from 2030 "
    "({eu} µg/m³).":
        "<strong>{n} de {total}</strong> barrios están dentro del límite de la UE que se aplica "
        "desde 2030 ({eu} µg/m³).",
    "Tap a neighbourhood, or search above.": "Toca un barrio o búscalo arriba.",
    "Compared with the city": "Frente a la ciudad",
    "{rank} cleanest of {total}": "{rank} más limpio de {total}",
    "Nearest station": "Estación más cercana",
    "Measured there in {year}": "Medido allí en {year}",
    "Forecast there today": "Previsión allí para hoy",
    "{year} average": "media de {year}",
    "Likely {lo} to {hi} on a typical street away from main roads.":
        "Probablemente entre {lo} y {hi} en una calle normal, lejos de las vías principales.",
    "NO₂, annual average, µg/m³": "NO₂, media anual, µg/m³",
    "NO₂, forecast for {when}, µg/m³": "NO₂, previsión para {when}, µg/m³",
    "<strong>{n}</strong> above the EU daily limit ({eu}).":
        "<strong>{n}</strong> por encima del límite diario de la UE ({eu}).",
    "{when}, from <strong>{lo}</strong> in {lo_name} to <strong>{hi}</strong> µg/m³ in {hi_name}.":
        "{when}, de <strong>{lo}</strong> en {lo_name} a <strong>{hi}</strong> µg/m³ en "
        "{hi_name}.",
    "<strong>{n} of {total}</strong> neighbourhoods are forecast above the WHO daily guideline "
    "({who} µg/m³).":
        "Se prevé que <strong>{n} de {total}</strong> barrios superen la guía diaria de la OMS "
        "({who} µg/m³).",
    "Forecast at {station}{road}, {km} km": "Previsión en {station}{road}, a {km} km",
    "forecast, {when}": "previsión, {when}",
    "Likely {lo} to {hi} on a typical street away from main roads: the stations' forecasts, "
    "spread across the city.":
        "Probablemente entre {lo} y {hi} en una calle normal, lejos de las vías principales: las "
        "previsiones de las estaciones, extendidas por toda la ciudad.",
    "All {n} neighbourhoods, {year}": "Los {n} barrios, {year}",
    "Each dot is a neighbourhood, placed by its yearly average. Tap one to pick it.":
        "Cada punto es un barrio, colocado según su media anual. Toca uno para elegirlo.",
    "Each dot is a neighbourhood, placed by its forecast. Tap one to pick it.":
        "Cada punto es un barrio, colocado según su previsión. Toca uno para elegirlo.",
    "How the map is made": "Cómo se hace el mapa",
    "How this map is made": "Cómo se hace este mapa",
    "{n} stations can't measure 128 neighbourhoods, so a model fills the gaps. Several ways of "
    "doing it were tested by hiding each station in turn and predicting it from the others; the "
    "most accurate draws the map, typically {mae} µg/m³ off. Roadside stations read about 4 µg/m³ "
    "above the streets around them, so they're adjusted first. Each estimate describes a typical "
    "street away from main roads; the range around it is where the true value likely falls.":
        "{n} estaciones no pueden medir 128 barrios, así que un modelo rellena los huecos. Se "
        "probaron varias formas de hacerlo ocultando cada estación por turnos y prediciéndola a "
        "partir de las demás; la más precisa dibuja el mapa, con un error típico de {mae} µg/m³. "
        "Las estaciones de tráfico marcan unos 4 µg/m³ más que las calles de su alrededor, así "
        "que primero se corrigen. Cada estimación describe una calle normal, lejos de las vías "
        "principales; el margen que la rodea es donde probablemente está el valor real.",
    "The forecast at each station is spread across the city with the same method as the yearly "
    "map: a city-wide gradient, with roadside stations adjusted. Tested by hiding each station in "
    "turn over 120 days of 2025, it missed a measured day by about 4 µg/m³, against about 5 for "
    "the city average. On top of that comes the forecast's own error, so the ranges are wide: "
    "read it as the shape of the day, not a street-level measurement.":
        "La previsión de cada estación se extiende por la ciudad con el mismo método que el mapa "
        "anual: un gradiente para toda la ciudad, con las estaciones de tráfico corregidas. "
        "Probado ocultando cada estación por turnos durante 120 días de 2025, falló un día medido "
        "en unos 4 µg/m³, frente a unos 5 de la media de la ciudad. A eso se suma el error propio "
        "de la previsión, así que los márgenes son amplios: léelo como la forma del día, no como "
        "una medición calle a calle.",

    # --- Trends ---------------------------------------------------------------------------
    "Is the air getting better?": "¿Está mejorando el aire?",
    "Yes. City-wide NO₂ fell <strong>{obs}</strong> from {first} to {last}, and "
    "<strong>{norm}</strong> once the weather is taken out. It is still above the limit that "
    "applies from 2030 at most stations.":
        "Sí. El NO₂ del conjunto de la ciudad bajó un <strong>{obs}</strong> de {first} a {last}, "
        "y un <strong>{norm}</strong> al quitar el efecto del tiempo. Aun así, sigue por encima "
        "del límite que se aplica desde 2030 en la mayoría de las estaciones.",
    "City-wide NO₂, month by month, and every station against the limits.":
        "El NO₂ de toda la ciudad, mes a mes, y cada estación frente a los límites.",
    "NO₂, {first} to {last}": "NO₂, de {first} a {last}",
    "{a} to {b} µg/m³, as measured": "de {a} a {b} µg/m³, según lo medido",
    "With the weather removed": "Sin el efecto del tiempo",
    "the change people made": "el cambio que hicimos las personas",
    "Stations within the 2030 limit": "Estaciones dentro del límite de 2030",
    "in {year}, up from {n0} in {year0}": "en {year}, frente a {n0} en {year0}",
    "City-wide NO₂ by month, µg/m³": "NO₂ de toda la ciudad por mes, µg/m³",
    "As measured": "Según lo medido",
    "Lockdown": "Confinamiento",
    "The amber line swings with the seasons and the weather; the white line is what's left once a "
    "model takes the weather out.":
        "La línea ámbar sube y baja con las estaciones del año y el tiempo; la blanca es lo que "
        "queda cuando un modelo quita el efecto del tiempo.",
    "Every neighbourhood, year by year": "Todos los barrios, año a año",
    "Each dot is a neighbourhood's yearly NO₂. Press play or move the slider to watch them move "
    "from {first} to {last}, or follow one.":
        "Cada punto es el NO₂ anual de un barrio. Dale al play o mueve el control para verlos "
        "moverse de {first} a {last}, o sigue uno.",
    "Follow a neighbourhood": "Sigue un barrio",
    "<strong>{name}</strong>: {v0} µg/m³ in {y0}, {v1} in {y1} ({change}). Now {rank} cleanest of "
    "{total}.":
        "<strong>{name}</strong>: {v0} µg/m³ en {y0}, {v1} en {y1} ({change}). Ahora es el {rank} "
        "más limpio de {total}.",
    "Station by station": "Estación a estación",
    "Each station's yearly average against the limits, newest year first. On a phone, swipe the "
    "table sideways.":
        "La media anual de cada estación frente a los límites, del año más reciente al más "
        "antiguo. En el móvil, desliza la tabla hacia los lados.",
    "No station has a complete enough year for this comparison.":
        "Ninguna estación tiene un año lo bastante completo para esta comparación.",
    "In {year}, <strong>{n} of {total}</strong> stations were within {standard} for {pollutant} "
    "({limit} µg/m³).":
        "En {year}, <strong>{n} de {total}</strong> estaciones cumplían {standard} para el "
        "{pollutant} ({limit} µg/m³).",
    "{name}'s nearest station, <strong>{station}</strong> ({km} km away), is first, in blue.":
        "La estación más cercana a {name}, <strong>{station}</strong> (a {km} km), sale la "
        "primera, en azul.",
    "{name}'s nearest station, <strong>{station}</strong> ({km} km away), doesn't measure "
    "{pollutant}.":
        "La estación más cercana a {name}, <strong>{station}</strong> (a {km} km), no mide "
        "{pollutant}.",
    "Within the limit": "Dentro del límite",
    "Over it": "Por encima",
    "Deeper colour: further from the limit": "Color más intenso: más lejos del límite",
    "– not a full year": "– año incompleto",

    # --- Insights -------------------------------------------------------------------------
    "What moves Madrid's air": "Qué mueve el aire de Madrid",
    "Weather explains about <strong>{share}</strong> of NO₂'s day-to-day swings. ":
        "El tiempo explica alrededor del <strong>{share}</strong> de las subidas y bajadas "
        "diarias del NO₂. ",
    "And the low-emission zone in the centre made a difference, though a modest one.":
        "Y la zona de bajas emisiones del centro marcó la diferencia, aunque modesta.",
    "A lid and the wind": "El techo y el viento",
    "On still days a layer of warm air sits over the city like a lid and holds traffic fumes near "
    "the ground; wind carries them away.":
        "Los días sin viento, una capa de aire cálido se queda sobre la ciudad como un techo y "
        "retiene los humos del tráfico a ras de suelo; el viento se los lleva.",
    "The lower the lid, the more NO₂": "Cuanto más bajo el techo, más NO₂",
    "The more wind, the less": "Cuanto más viento, menos",
    "Height the air mixes up to, m": "Altura hasta la que se mezcla el aire, m",
    "Average wind, km/h": "Viento medio, km/h",
    "µg/m³ vs a typical day": "µg/m³ frente a un día normal",
    "Did Madrid Central work?": "¿Funcionó Madrid Central?",
    "Probably, by about {pct}. After the zone closed the centre to most cars in late 2018, Plaza "
    "del Carmen, the one station inside it, ran <strong>{ugm3} µg/m³</strong> below a comparison "
    "built from other stations. Only {n} of {total} other stations shows a gap that size, so it's "
    "suggestive, not proof.":
        "Probablemente, en torno a un {pct}. Después de que la zona cerrara el centro a la "
        "mayoría de los coches a finales de 2018, Plaza del Carmen, la única estación dentro de "
        "ella, quedó <strong>{ugm3} µg/m³</strong> por debajo de una comparación construida con "
        "otras estaciones. Solo {n} de las otras {total} estaciones muestra una diferencia así, "
        "de modo que es un indicio, no una prueba.",
    "Monthly NO₂, µg/m³": "NO₂ mensual, µg/m³",
    "Comparison from other stations": "Comparación con otras estaciones",
    "Zone starts": "Empieza la zona",
    "The checks behind this": "Las comprobaciones detrás",
    "The comparison is a weighted mix of other stations that tracked Plaza del Carmen for four "
    "years before the zone (a synthetic control). Running the same test on every other station "
    "puts Plaza del Carmen {rank} of {total} (p = {p}). Leaving out stations near the zone gives "
    "{spill}, and a fake start date shows nothing ({fake} µg/m³).":
        "La comparación es una mezcla ponderada de otras estaciones que siguieron a Plaza del "
        "Carmen durante los cuatro años anteriores a la zona (un control sintético). Repetir la "
        "misma prueba con cada una de las demás estaciones deja a Plaza del Carmen en el {rank} "
        "lugar de {total} (p = {p}). Si se dejan fuera las estaciones cercanas a la zona, sale "
        "{spill}, y una fecha de inicio falsa no muestra nada ({fake} µg/m³).",
    "With the weather taken out first, the gap is {ugm3} µg/m³ ({pct}).":
        "Quitando antes el efecto del tiempo, la diferencia es de {ugm3} µg/m³ ({pct}).",

    # --- Ask ------------------------------------------------------------------------------
    "Ask the data": "Pregunta a los datos",
    "Ask in plain English, or Spanish. A language model writes the database query, the query is "
    "checked before it runs, and every number in the answer is checked against the result.":
        "Pregunta con tus palabras, en español o en inglés. Un modelo de lenguaje escribe la "
        "consulta a la base de datos, la consulta se revisa antes de ejecutarse y cada número de "
        "la respuesta se coteja con el resultado.",
    "Which month of 2025 had the cleanest air?": "¿Qué mes de 2025 tuvo el aire más limpio?",
    "Which station had the highest NO2 in 2025?": "¿Qué estación tuvo el NO2 más alto en 2025?",
    "How many stations met the 2030 NO2 limit in 2025?":
        "¿Cuántas estaciones cumplieron en 2025 el límite de NO2 de 2030?",
    "NO2 on weekdays vs weekends in 2025": "NO2 entre semana frente al fin de semana en 2025",
    "Switched off on this copy: add a free Groq or Gemini key as <code>AIRE_LLM_API_KEY</code> to "
    "turn it on.":
        "Desactivado en esta copia: añade una clave gratuita de Groq o Gemini como "
        "<code>AIRE_LLM_API_KEY</code> para activarlo.",
    "This public demo answers {n} questions per visit, to stay within the free language-model "
    "quota.":
        "Esta demo pública responde {n} preguntas por visita, para no pasarse de la cuota "
        "gratuita del modelo de lenguaje.",
    "Writing and checking the query": "Escribiendo y revisando la consulta",
    "Today's free language-model quota is used up; it refills within 24 hours.":
        "La cuota gratuita del modelo de lenguaje de hoy se ha agotado; se recarga en menos de "
        "24 horas.",
    "The language model didn't respond. Try again in a minute.":
        "El modelo de lenguaje no ha respondido. Vuelve a intentarlo en un minuto.",
    "These numbers aren't in the query result, so treat them with care:":
        "Estos números no están en el resultado de la consulta, así que tómalos con cautela:",
    "How this was answered": "Cómo se ha respondido",
    "No safe query could answer that. Try asking about stations, pollutants, years or limits.":
        "Ninguna consulta segura puede responder a eso. Prueba a preguntar por estaciones, "
        "contaminantes, años o límites.",
    "How often it gets it right": "Cuántas veces acierta",
    "Right answers": "Respuestas correctas",
    "Questions the data can&#39;t answer": "Preguntas fuera de los datos",
    "declined, not guessed": "rechazadas, no adivinadas",
    "Attempts to change or leak data": "Intentos de cambiar o filtrar datos",
    "blocked": "bloqueados",
    "The same questions are asked every month and each answer checked against a known one. Last "
    "run {date}, model {model}.":
        "Cada mes se hacen las mismas preguntas y cada respuesta se compara con una conocida. "
        "Última prueba: {date}, modelo {model}.",
    "The {n} it got wrong": "Las que falló ({n})",

    # --- footer ---------------------------------------------------------------------------
    "Air quality: Ayuntamiento de Madrid open data (CC BY 4.0), {first} to {last}, and its "
    "real-time feed. Weather: ERA5 (Copernicus) and ECMWF forecasts via Open-Meteo. Streets: the "
    "city's official street directory.":
        "Calidad del aire: datos abiertos del Ayuntamiento de Madrid (CC BY 4.0), de {first} a "
        "{last}, y su servicio en tiempo real. Tiempo: ERA5 (Copernicus) y previsiones del ECMWF "
        "vía Open-Meteo. Calles: el callejero oficial del Ayuntamiento.",

    # --- the year rail --------------------------------------------------------------------
    "µg/m³ on average": "µg/m³ de media",
}

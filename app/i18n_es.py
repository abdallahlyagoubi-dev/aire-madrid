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
    "Madrid air": "El aire de tu barrio",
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
    "Away from traffic": "Lejos del tráfico",
    "Average": "Media",
    "City average": "Media de la ciudad",
    "{n} of {total}": "{n} de {total}",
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
    "WHO guideline met": "Guía OMS cumplida",
    "2030 limit met": "Límite 2030 cumplido",
    "Today's limit met": "Límite actual cumplido",
    "Above the limit": "Por encima del límite",

    # --- how a day's air reads ------------------------------------------------------------
    "in every neighbourhood": "en todos los barrios",
    "in {n} of {total} neighbourhoods": "en {n} de {total} barrios",
    "mainly {cause}": "sobre todo {cause}",
    "Air quality is forecast to be {days}.": "Se espera una calidad del aire {days}.",
    "Air quality forecast: {days}.": "Previsión de la calidad del aire: {days}.",
    ", mainly because of {cause}": ", sobre todo por {cause}",
    ", both mainly because of {cause}": ", los dos días sobre todo por {cause}",
    "NO₂ from traffic": "el NO₂ del tráfico",
    "PM10 particles": "las partículas PM10",
    "fine particles (PM2.5)": "las partículas finas (PM2.5)",
    "sulphur dioxide (SO₂)": "el dióxido de azufre (SO₂)",
    "Every pollutant is within the WHO's daily guidelines.":
        "Todos los contaminantes están dentro de las guías diarias de la OMS.",
    "Above the WHO's daily guideline: {list}.": "Por encima de la guía diaria de la OMS: {list}.",
    "{pollutant} ({v}, guideline {who})": "{pollutant} ({v}; la guía es {who})",
    "NO₂ passes the EU daily limit at <strong>{n} of {total}</strong> stations.":
        "El NO₂ supera el límite diario de la UE en <strong>{n} de {total}</strong> estaciones.",
    "Expect about as much {pollutant} as on an average day.":
        "Habrá más o menos tanto {pollutant} como un día normal.",
    "Expect more {pollutant} than on an average day because of {up}.":
        "Habrá más {pollutant} que un día normal por {up}.",
    "Expect more {pollutant} than on an average day because of {up}, despite {down}.":
        "Habrá más {pollutant} que un día normal por {up}, pese a {down}.",
    "Expect less {pollutant} than on an average day thanks to {down}.":
        "Habrá menos {pollutant} que un día normal gracias a {down}.",
    "Expect less {pollutant} than on an average day thanks to {down}, despite {up}.":
        "Habrá menos {pollutant} que un día normal gracias a {down}, pese a {up}.",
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
    "the weekend": "ser fin de semana",
    "high ozone in recent days": "el ozono alto de los últimos días",
    "low ozone in recent days": "el poco ozono de los últimos días",
    "particles already in the air": "las partículas que ya hay en el aire",
    "sun and heat": "el sol y el calor",
    "the heat": "el calor",
    "cloudy skies": "las nubes",
    "the time of year": "la época del año",

    # --- the bar at the top ---------------------------------------------------------------
    "Madrid's skyline. The haze behind it follows each day's air.":
        "El perfil de Madrid. La bruma que tiene detrás sigue el aire de cada día.",
    "Today's forecast: <b>{word}</b>, {cause}. The haze behind the skyline follows it.":
        "Previsión para hoy: <b>{word}</b>, {cause}. La bruma tras el perfil de la ciudad la sigue.",

    # --- Today ----------------------------------------------------------------------------
    "Air quality right now": "Calidad del aire ahora",
    "Pollution in the air, µg/m³": "Contaminación en el aire, µg/m³",
    "measured at {hour}": "medido a las {hour}",
    "The city's live readings aren't answering right now; the forecast is below.":
        "El servicio en tiempo real del Ayuntamiento no responde ahora mismo; la previsión está "
        "debajo.",
    "City averages in µg/m³, each on its own scale.":
        "Medias de la ciudad en µg/m³, cada una en su propia escala.",
    "City": "Ciudad",
    "{when}, mainly {cause} ({v} µg/m³)": "{when}, sobre todo {cause} ({v} µg/m³)",
    "fair or better in {year}: {rank} best of {total} neighbourhoods":
        "buenos o razonables en {year}: el {rank} mejor de {total} barrios",
    "Forecast in µg/m³, coloured by each pollutant's rating. A dash means the station doesn't "
    "measure it.":
        "Previsión en µg/m³, con el color de la calificación de cada contaminante. Un guion: la "
        "estación no lo mide.",
    "The station nearest {where}, <strong>{station}</strong>, doesn't measure {pollutant}.":
        "La estación más cercana a {where}, <strong>{station}</strong>, no mide {pollutant}.",
    "Live so far": "En directo",
    "{v} over {n} days": "{v} en {n} días",
    "Closer than “same as yesterday”": "Mejor que «igual que ayer»",
    "NO₂, year by year": "NO₂, año a año",
    "For NO₂, it caught {recall} of the days above the EU daily limit.":
        "En el NO₂, detectó el {recall} de los días por encima del límite diario de la UE.",
    "Saharan dust is a blind spot: the model only sees it once it has arrived.":
        "El polvo del Sáhara es un punto ciego: el modelo solo lo ve cuando ya ha llegado.",
    "Tested on past years, each predicted by a model that never saw it, with the weather that "
    "happened; live forecasts carry the weather forecast's own errors too. Every night's forecast "
    "is kept and scored against what the stations then measure.":
        "Probada con años anteriores, cada uno predicho por un modelo que no lo había visto y con "
        "el tiempo que hizo de verdad; las previsiones en directo arrastran además los errores de "
        "la previsión meteorológica. La previsión de cada noche se guarda y se compara con lo que "
        "luego miden las estaciones.",
    "Tonight's forecast hasn't been made yet.": "La previsión de esta noche aún no está hecha.",
    "This forecast is from {date}; the nightly update hasn't run since.":
        "Esta previsión es del {date}; la actualización nocturna no se ha ejecutado desde entonces.",
    "Sunny": "Soleado",
    "Sun and cloud": "Sol y nubes",
    "Cloudy": "Nublado",
    "Rain": "Lluvia",
    "Showers": "Chubascos",
    "and hazy": "y con boina",
    "The sky, hour by hour": "El cielo, hora a hora",
    "Fumes stay in the layer of air that mixes; the warmer its colour here, the more NO₂ is "
    "forecast. Tonight it sinks to about {m} m, below the Cuatro Torres; by day the sun lifts it.":
        "Los humos se quedan en la capa de aire que se mezcla; cuanto más cálido es aquí su color, "
        "más NO₂ se espera. Esta noche baja hasta unos {m} m, por debajo de las Cuatro Torres; de "
        "día el sol la levanta.",
    "Weather and mixing height, hour by hour, {start} to {end}":
        "Tiempo y altura de mezcla, hora a hora, del {start} al {end}",
    "The cloud band thickens as the sky clouds over. Temperature in °C; rain in mm for each hour "
    "(under 2 mm is light rain); arrows show where the wind blows, in km/h. Tap or hover any hour "
    "for its numbers.":
        "La franja de nubes engorda a medida que se cubre el cielo. Temperatura en °C; lluvia en "
        "mm por hora (menos de 2 mm es lluvia débil); las flechas señalan hacia dónde sopla el "
        "viento, en km/h. Toca o pasa el ratón por cualquier hora para ver sus datos.",
    "Your street": "Tu calle",
    "Type an address or a neighbourhood: its air now, today, and how it usually compares.":
        "Escribe una dirección o un barrio: su aire ahora, hoy, y cómo suele quedar frente al resto.",
    "e.g. Calle de Alcalá 120, or Goya": "p. ej. Calle de Alcalá 120, o Goya",
    "Did you mean": "Quizá buscabas",
    "Nothing in Madrid matches that. Try a street name as it's signposted.":
        "No hay nada en Madrid con ese nombre. Prueba con el nombre de la calle tal como aparece "
        "en la placa.",
    "That address is outside the mapped neighbourhoods.":
        "Esa dirección está fuera de los barrios del mapa.",
    "See it on the map": "Verlo en el mapa",
    "<b>{label}</b> is in": "<b>{label}</b> está en",
    "Every station": "Todas las estaciones",
    "Each dot is a monitoring station. It is rated on the pollutants it measures, so one without "
    "ozone can look better than its streets on an ozone day.":
        "Cada punto es una estación de medición. Se califica por los contaminantes que mide, así "
        "que una sin ozono puede salir mejor que sus calles un día de ozono.",
    "In blue: <strong>{station}</strong>, the station nearest {where} ({km} km).":
        "En azul: <strong>{station}</strong>, la estación más cercana a {where} ({km} km).",
    "Bars are the forecast; whiskers the range it fell within 8 times in 10 when tested on past "
    "years. Roadside stations sit next to traffic and read higher than the streets around them.":
        "Las barras son la previsión; los bigotes, el margen en el que cayó 8 de cada 10 veces al "
        "probarla con años anteriores. Las estaciones de tráfico están pegadas a la calzada y "
        "marcan más que las calles de su alrededor.",
    "How good is the forecast?": "¿Cómo de buena es la previsión?",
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
    "Over {n} h, heaviest around {when}. Rain cleans the air.":
        "Durante {n} h, con más fuerza hacia las {when}. La lluvia limpia el aire.",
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
    "The neighbourhood estimates haven't been built yet.":
        "Las estimaciones por barrio aún no se han calculado.",
    "Search a street or neighbourhood": "Busca una calle o un barrio",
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
    "From <strong>{lo}</strong> in {lo_name} to <strong>{hi}</strong> µg/m³ in {hi_name}.":
        "De <strong>{lo}</strong> en {lo_name} a <strong>{hi}</strong> µg/m³ en {hi_name}.",
    "<strong>{n} of {total}</strong> neighbourhoods are within the EU limit that applies from 2030 "
    "({eu} µg/m³).":
        "<strong>{n} de {total}</strong> barrios están dentro del límite de la UE que se aplica "
        "desde 2030 ({eu} µg/m³).",
    "Tap a neighbourhood, or search above.": "Toca un barrio o búscalo arriba.",
    "Compared with the city": "Frente a la ciudad",
    "Nearest station": "Estación más cercana",
    "Measured there in {year}": "Medido allí en {year}",
    "Forecast there today": "Previsión allí para hoy",
    "{year} average": "media de {year}",
    "forecast, {when}": "previsión, {when}",
    "All {n} neighbourhoods, {year}": "Los {n} barrios, {year}",
    "Each dot is a neighbourhood, placed by its yearly average. Tap one to pick it.":
        "Cada punto es un barrio, colocado según su media anual. Toca uno para elegirlo.",
    "How this map is made": "Cómo se hace este mapa",

    # --- Trends ---------------------------------------------------------------------------
    "Is the air getting better?": "¿Está mejorando el aire?",
    "With the weather removed": "Sin el efecto del tiempo",
    "City-wide NO₂ by month, µg/m³": "NO₂ de toda la ciudad por mes, µg/m³",
    "As measured": "Según lo medido",
    "Lockdown": "Confinamiento",
    "The amber line swings with the seasons and the weather; the white line is what's left once a "
    "model takes the weather out.":
        "La línea ámbar sube y baja con las estaciones del año y el tiempo; la blanca es lo que "
        "queda cuando un modelo quita el efecto del tiempo.",
    "Follow a neighbourhood": "Sigue un barrio",
    "<strong>{name}</strong>: {v0} µg/m³ in {y0}, {v1} in {y1} ({change}). Now {rank} lowest of "
    "{total}.":
        "<strong>{name}</strong>: {v0} µg/m³ en {y0}, {v1} en {y1} ({change}). Ahora es el {rank} "
        "más bajo de {total}.",
    "Station by station": "Estación a estación",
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
    "* far below every other station: probably a faulty sensor":
        "* muy por debajo de las demás estaciones: probablemente un sensor averiado",

    # --- Insights -------------------------------------------------------------------------
    "What moves Madrid's air": "Qué mueve el aire de Madrid",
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

    # --- Trends: ozone beside NO₂ ----------------------------------------------------------------
    "Mostly. NO₂ fell <strong>{obs}</strong> from {first} to {last}, and far more days have fair "
    "air. But ozone is going the other way: an average station had too much of it on "
    "<strong>{o1}</strong> days in {last_o}, against {o0} in {first_o}.":
        "En general, sí. El NO₂ bajó un <strong>{obs}</strong> de {first} a {last} y hay muchos más "
        "días con aire razonable. Pero el ozono va al revés: una estación media lo tuvo demasiado "
        "alto <strong>{o1}</strong> días en {last_o}, frente a {o0} en {first_o}.",
    "NO₂ month by month, and every station against the limits.":
        "El NO₂ mes a mes, y cada estación frente a los límites.",
    "Days fair or better": "Días buenos o razonables",
    "in a typical neighbourhood, {first} to {last}": "en un barrio típico, de {first} a {last}",
    "NO₂, yearly average": "NO₂, media anual",
    "{a} to {b} µg/m³; {norm} with the weather removed":
        "de {a} a {b} µg/m³; {norm} sin el efecto del tiempo",
    "Days with too much ozone": "Días con demasiado ozono",
    "at an average station; the EU allows {n}": "en una estación media; la UE permite {n}",
    "Days a year with ozone above 120 µg/m³, average station":
        "Días al año con el ozono por encima de 120 µg/m³, estación media",
    "from 2030": "desde 2030",
    "Ozone isn't emitted: sunlight makes it out of fumes and vapours, and fresh exhaust destroys it. "
    "So part of the rise may be the other side of cleaner traffic. With the weather taken out it has "
    "still gone up every year since 2021, and the cause isn't known yet.":
        "El ozono no se emite: la luz del sol lo forma a partir de humos y vapores, y los gases "
        "recién salidos de los coches lo destruyen. Así que parte de la subida puede ser la otra "
        "cara de un tráfico más limpio. Aun quitando el efecto del tiempo, ha subido cada año desde "
        "2021, y todavía no se sabe por qué.",
    "Every neighbourhood, year by year": "Todos los barrios, año a año",
    "Each dot is a neighbourhood. Press play or move the slider to watch them move, or follow one.":
        "Cada punto es un barrio. Dale al play o mueve el control para verlos moverse, o sigue uno.",
    "The yearly average of NO₂, in µg/m³. Within the 2030 limit of {limit}: <strong>{a}</strong> of "
    "{total} neighbourhoods in {first}, <strong>{b}</strong> in {last}.":
        "La media anual de NO₂, en µg/m³. Dentro del límite de 2030, de {limit}: <strong>{a}</strong> "
        "de {total} barrios en {first}, <strong>{b}</strong> en {last}.",
    "Days a year with ozone above 120 µg/m³. Within the {now} the EU allows: <strong>{a}</strong> of "
    "{total} neighbourhoods in {first}, <strong>{b}</strong> in {last}.":
        "Días al año con el ozono por encima de 120 µg/m³. Dentro de los {now} que permite la UE: "
        "<strong>{a}</strong> de {total} barrios en {first}, <strong>{b}</strong> en {last}.",
    "Days a year with fair air or better, all pollutants together, so further right is cleaner. A "
    "typical neighbourhood went from <strong>{a}</strong> in {first} to <strong>{b}</strong> in "
    "{last}.":
        "Días al año con aire bueno o razonable, con todos los contaminantes juntos: cuanto más a la "
        "derecha, más limpio. Un barrio típico pasó de <strong>{a}</strong> en {first} a "
        "<strong>{b}</strong> en {last}.",
    "<strong>{name}</strong>: {v0} days in {y0}, {v1} in {y1}. Now {rank} fewest of {total}.":
        "<strong>{name}</strong>: {v0} días en {y0}, {v1} en {y1}. Ahora es el {rank} con menos, de "
        "{total}.",
    "<strong>{name}</strong>: {v0} days in {y0}, {v1} in {y1}. Now {rank} best of {total}.":
        "<strong>{name}</strong>: {v0} días en {y0}, {v1} en {y1}. Ahora es el {rank} mejor de "
        "{total}.",
    "Within the EU's {n} days": "Dentro de los {n} días de la UE",
    "Above it": "Por encima",
    "Under a quarter of the year": "Menos de un cuarto del año",
    "Up to half of it": "Hasta la mitad",
    "More than half": "Más de la mitad",
    "Each station against the limits, newest year first: yearly averages, or the days above the limit "
    "for ozone and for SO₂'s daily ones. On a phone, swipe the table sideways.":
        "Cada estación frente a los límites, del año más reciente al más antiguo: medias anuales o, en "
        "el ozono y en los límites diarios del SO₂, los días por encima del límite. En el móvil, "
        "desliza la tabla hacia los lados.",
    "Each number is the days in the year when {pollutant} averaged more than {over} µg/m³. In {year}, "
    "<strong>{n} of {total}</strong> stations stayed within the {allowed} days of {standard}, which "
    "has no yearly figure for it.":
        "Cada número son los días del año en que el {pollutant} pasó de {over} µg/m³ de media. En "
        "{year}, <strong>{n} de {total}</strong> estaciones se quedaron dentro de los {allowed} días "
        "que marca {standard}, que no fija una cifra anual para él.",
    "Each number is the days in the year when ozone went above {over} µg/m³ for 8 hours. In {year}, "
    "<strong>{n} of {total}</strong> stations stayed within the {allowed} days of {standard}.":
        "Cada número son los días del año en que el ozono superó los {over} µg/m³ durante 8 horas. "
        "En {year}, <strong>{n} de {total}</strong> estaciones se quedaron dentro de los {allowed} "
        "días que marca {standard}.",
    "The EU judges the average of three years.": "La UE lo juzga con la media de tres años.",

    # --- Insights: ozone ------------------------------------------------------------------------
    "Weather explains about <strong>{share}</strong> of NO₂'s day-to-day swings, and sunshine makes "
    "ozone. ":
        "El tiempo explica alrededor del <strong>{share}</strong> de las subidas y bajadas diarias "
        "del NO₂, y el sol forma el ozono. ",
    "The low-emission zone in the centre made a difference, though a modest one.":
        "La zona de bajas emisiones del centro marcó la diferencia, aunque modesta.",
    "NO₂: a lid and the wind": "NO₂: el techo y el viento",
    "Ozone needs sun": "El ozono necesita sol",
    "NO₂ builds up on still winter days; ozone, on long sunny ones, because sunlight makes it. On days "
    "that reach {c:.0f} °C the city's average passed the EU's 120 µg/m³ <strong>{hot}</strong> of the "
    "time, and on the rest {rest}.":
        "El NO₂ se acumula los días de invierno sin viento; el ozono, los días largos y soleados, "
        "porque lo forma la luz del sol. Los días que llegan a {c:.0f} °C, la media de la ciudad "
        "superó los 120 µg/m³ de la UE el <strong>{hot}</strong> de las veces; el resto, {rest}.",
    "almost never": "casi nunca",
    "The more sunshine, the more ozone": "Cuanto más sol, más ozono",
    "Heat adds to it": "El calor lo aumenta",
    "Sunshine in the day, kWh/m²": "Sol recibido en el día, kWh/m²",
    "Average temperature, °C": "Temperatura media, °C",

    # --- Ask ------------------------------------------------------------------------------
    "Ask the data": "Pregunta a los datos",
    "Ask in plain English, or Spanish, about any day since 2014, the air right now, or the "
    "forecast for today and tomorrow. A language model writes the database query, the query is "
    "checked before it runs, and every number in the answer is checked against the result.":
        "Pregunta con tus palabras, en español o en inglés, por cualquier día desde 2014, por el "
        "aire de ahora mismo o por la previsión de hoy y mañana. Un modelo de lenguaje escribe la "
        "consulta a la base de datos, la consulta se revisa antes de ejecutarse y cada número de "
        "la respuesta se coteja con el resultado.",
    "What is the most polluted station today?": "¿Cuál es la estación más contaminada hoy?",
    "What will the air be like tomorrow?": "¿Cómo será el aire mañana?",
    "every day from {first} to {last}": "todos los días desde {first} hasta el {last}",
    "the air right now": "el aire de ahora mismo",
    "the forecast for today and tomorrow": "la previsión de hoy y mañana",
    "the forecast for today": "la previsión de hoy",
    "the forecast for tomorrow": "la previsión de mañana",
    "The data can't answer that. It covers {what}.":
        "Los datos no pueden responder a eso. Incluyen {what}.",
    "Tomorrow's forecast comes out during the night.":
        "La previsión de mañana sale durante la noche.",
    "The city's live readings aren't available at the moment: try again in a few minutes.":
        "Ahora mismo no se puede acceder a las lecturas en directo de la ciudad: vuelve a "
        "intentarlo en unos minutos.",
    "Which station had the most days with too much ozone in 2025?":
        "¿Qué estación tuvo más días con demasiado ozono en 2025?",
    "Which month of 2025 had the cleanest air?": "¿Qué mes de 2025 tuvo el aire más limpio?",
    "Which station had the highest NO2 in 2025?": "¿Qué estación tuvo el NO2 más alto en 2025?",
    "How many stations met the 2030 NO2 limit in 2025?":
        "¿Cuántas estaciones cumplieron en 2025 el límite de NO2 de 2030?",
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

    # --- the map: every pollutant -----------------------------------------------------------
    "Overall": "General",
    "NO₂": "NO₂",
    "Ozone": "Ozono",
    "PM10": "PM10",
    "PM2.5": "PM2.5",
    "SO₂": "SO₂",
    # the ratings, in the words of Spain's official index
    "Good": "Buena",
    "good": "buena",
    "fair": "razonable",
    "moderate": "regular",
    "poor": "desfavorable",
    "very poor": "muy desfavorable",
    "extremely poor": "extr. desfavorable",
    "Fair": "Razonablemente buena",
    "Moderate": "Regular",
    "Poor": "Desfavorable",
    "Very poor": "Muy desfavorable",
    "Extremely poor": "Extremadamente desfavorable",
    "Past years": "Años anteriores",
    "Stations": "Estaciones",
    "at {hour}": "a las {hour}",
    "The air in each of Madrid's 128 neighbourhoods: now, today, tomorrow and since 2014. "
    "Tap one, or search a street.":
        "El aire en cada uno de los 128 barrios de Madrid: ahora, hoy, mañana y desde 2014. "
        "Toca uno o busca una calle.",
    "Reading the city's stations…": "Leyendo las estaciones de la ciudad…",
    "The city's live service isn't answering, so this is today's forecast.":
        "El servicio en tiempo real del Ayuntamiento no responde, así que esta es la previsión "
        "de hoy.",
    "<strong>{level}</strong> in {n} of {total} neighbourhoods {when}, mainly because of {cause}.":
        "<strong>{level}</strong> en {n} de {total} barrios {when}, sobre todo por {cause}.",
    "<strong>{level}</strong> in {n} of {total} neighbourhoods {when}.":
        "<strong>{level}</strong> en {n} de {total} barrios {when}.",
    "<strong>{level}</strong> in every neighbourhood {when}, mainly because of {cause}.":
        "<strong>{level}</strong> en todos los barrios {when}, sobre todo por {cause}.",
    "<strong>{level}</strong> in every neighbourhood {when}.":
        "<strong>{level}</strong> en todos los barrios {when}.",
    "main cause: {cause}": "causa principal: {cause}",
    "every pollutant is low": "todos los contaminantes están bajos",
    "Main cause: <b>{cause}</b>": "Causa principal: <b>{cause}</b>",
    "Every pollutant is low": "Todos los contaminantes están bajos",
    "The worst pollutant sets the rating.": "El peor contaminante marca la calificación.",
    "City averages. The worst pollutant sets the rating.":
        "Medias de la ciudad. El peor contaminante marca la calificación.",
    "A normal day outdoors for almost everyone.":
        "Un día normal al aire libre para casi todo el mundo.",
    "Fine for most people; if you have asthma or a heart condition, watch for symptoms during "
    "hard exercise.":
        "Sin problema para la mayoría; si tienes asma o problemas de corazón, vigila los síntomas "
        "al hacer ejercicio intenso.",
    "Worth cutting down on hard exercise outdoors, above all for children, older people and "
    "anyone with asthma or a heart condition.":
        "Conviene reducir el ejercicio intenso al aire libre, sobre todo en niños, personas "
        "mayores y quienes tengan asma o problemas de corazón.",
    "European Air Quality Index": "Índice Europeo de Calidad del Aire",
    "Station, in the colour of its own reading": "Estación, con el color de su propia lectura",
    "{pollutant}, µg/m³, {when}": "{pollutant}, µg/m³, {when}",
    "{pollutant}, average for {year}, µg/m³": "{pollutant}, media de {year}, µg/m³",
    "About <strong>{v} µg/m³</strong> of {pollutant} across the whole city {when}: "
    "<strong>{level}</strong>.":
        "Unos <strong>{v} µg/m³</strong> de {pollutant} en toda la ciudad {when}: "
        "<strong>{level}</strong>.",
    "About <strong>{v} µg/m³</strong> of {pollutant} across the city in {year}.":
        "Unos <strong>{v} µg/m³</strong> de {pollutant} en la ciudad en {year}.",
    "That is": "Eso está",
    "{pollutant} comes mostly from the wider region and barely changes from one neighbourhood to "
    "the next, so the city gets one value. Turn on the stations to see each reading.":
        "Las {pollutant} vienen sobre todo de fuera de la ciudad y apenas cambian de un barrio a "
        "otro, así que toda la ciudad lleva un solo valor. Activa las estaciones para ver cada "
        "lectura.",
    "There aren't enough {pollutant} readings to show this right now.":
        "Ahora mismo no hay suficientes lecturas de {pollutant} para mostrar esto.",
    "<strong>{n} of {total}</strong> neighbourhoods are above the WHO's short-term guideline "
    "({who} µg/m³).":
        "<strong>{n} de {total}</strong> barrios están por encima de la guía a corto plazo de la "
        "OMS ({who} µg/m³).",
    "Every neighbourhood is within the WHO's short-term guideline ({who} µg/m³).":
        "Todos los barrios están dentro de la guía a corto plazo de la OMS ({who} µg/m³).",
    "within the WHO's short-term guideline ({who})":
        "dentro de la guía a corto plazo de la OMS ({who})",
    "above the WHO's short-term guideline ({who})":
        "por encima de la guía a corto plazo de la OMS ({who})",
    "within the WHO guideline ({who})": "dentro de la guía de la OMS ({who})",
    "above the WHO guideline ({who}), within the 2030 limit ({eu})":
        "por encima de la guía de la OMS ({who}) y dentro del límite de 2030 ({eu})",
    "above the 2030 limit ({eu30}), within today's ({eu})":
        "por encima del límite de 2030 ({eu30}) y dentro del actual ({eu})",
    "Likely between {lo} and {hi}.": "Probablemente entre {lo} y {hi}.",
    "Likely {lo} to {hi} at a typical spot, busy streets included.":
        "Probablemente entre {lo} y {hi} en un punto cualquiera, incluidas las calles con tráfico.",
    "{rank} lowest of {total}": "{rank} más bajo de {total}",
    "{rank} fewest of {total}": "{rank} con menos, de {total}",
    "{rank} best of {total} neighbourhoods.": "El {rank} mejor de {total} barrios.",
    "Measured {when}": "Medido {when}",
    "Measured at {station}, {km} km away": "Medido en {station}, a {km} km",
    "Forecast at {station}, {km} km away": "Previsión en {station}, a {km} km",
    "From {lo} to {hi} µg/m³ at the {n} stations that measure it.":
        "Entre {lo} y {hi} µg/m³ en las {n} estaciones que las miden.",
    "the whole city's average": "la media de toda la ciudad",
    "Over the years PM2.5 does the most harm: in 2022 it was linked to about "
    "239,000 deaths in the EU, against 70,000 for ozone and 48,000 for NO₂ (European Environment "
    "Agency).":
        "Con los años, las PM2.5 son las que más daño hacen: en 2022 se "
        "relacionaron con unas 239.000 muertes en la UE, frente a 70.000 del ozono y 48.000 del "
        "NO₂ (Agencia Europea de Medio Ambiente).",
    "SO₂ comes mostly from burning fuel with sulphur in it, such as coal or heavy oil. Madrid has "
    "little of it and few stations still measure it, so the city gets one value. Turn on the "
    "stations to see each reading.":
        "El SO₂ viene sobre todo de quemar combustibles con azufre, como el carbón o el fueloil. En "
        "Madrid hay poco y ya lo miden pocas estaciones, así que la ciudad lleva un solo valor. "
        "Activa las estaciones para ver cada lectura.",
    "within the 2030 limit ({eu})": "dentro del límite de 2030 ({eu})",
    "above the 2030 limit ({eu})": "por encima del límite de 2030 ({eu})",
    "There is no yearly health limit today, and the WHO only sets a daily guideline, {who}.":
        "Hoy no hay límite anual para la salud, y la OMS solo fija una guía diaria, de {who}.",
    "Its {n} stations averaged from {lo} to {hi} µg/m³.":
        "Las medias de sus {n} estaciones van de {lo} a {hi} µg/m³.",
    "Every station, {when}": "Todas las estaciones, {when}",
    "Each dot is a station that measures {pollutant}.":
        "Cada punto es una estación que mide {pollutant}.",
    "Each dot is a neighbourhood. Tap one to pick it.":
        "Cada punto es un barrio. Toca uno para elegirlo.",
    "Traffic aside, it rises by about <strong>{per_km} µg/m³</strong> for every kilometre "
    "towards the {towards}.":
        "Aparte del tráfico, sube unos <strong>{per_km} µg/m³</strong> por cada kilómetro hacia "
        "el {towards}.",

    # --- the map: past years, counted in days ---------------------------------------------------
    "days": "días",
    "{n} days": "{n} días",
    "in {year}": "en {year}",
    "of {days} in {year}": "de {days} en {year}",
    "days fair or better": "días buenos o razonables",
    "fair or better, of {days}": "buenos o razonables, de {days}",
    "Days fair or better in {year}": "Días buenos o razonables en {year}",
    "In {year} the air was fair or better on <strong>{n}</strong> of {days} days in a typical "
    "neighbourhood.":
        "En {year}, en un barrio típico, el aire fue bueno o razonablemente bueno "
        "<strong>{n}</strong> de {days} días.",
    "From <strong>{lo}</strong> days in {lo_name} to <strong>{hi}</strong> in {hi_name}.":
        "De <strong>{lo}</strong> días en {lo_name} a <strong>{hi}</strong> en {hi_name}.",
    "On the other days the rating was set by {first} {a} of the time and by {second} {b}.":
        "Los demás días la calificación la marcó {first} el {a} de las veces y {second} el {b}.",
    "Madrid since {year}": "Madrid desde {year}",
    "{name} since {year}": "{name} desde {year}",
    "The share of each year's days at each rating.":
        "Qué parte de los días de cada año tuvo cada calificación.",
    "The share of each year's days at each rating, averaged over the neighbourhoods.":
        "Qué parte de los días de cada año tuvo cada calificación, de media entre los barrios.",
    "Days with fair air or better went from <strong>{a}</strong> in {first} to "
    "<strong>{b}</strong> in {last}.":
        "Los días con aire bueno o razonablemente bueno pasaron de <strong>{a}</strong> en {first} "
        "a <strong>{b}</strong> en {last}.",
    "What spoils the rest is changing: NO₂ set the rating on {n1} of them in {first} and {n2} in "
    "{last}, while ozone went from {o1} to {o2}.":
        "Lo que estropea el resto está cambiando: el NO₂ marcó la calificación en el {n1} de ellos "
        "en {first} y en el {n2} en {last}, mientras que el ozono pasó del {o1} al {o2}.",
    "days above target": "días sobre el objetivo",
    "days above the ozone target": "días por encima del objetivo de ozono",
    "Days in {year} with ozone above 120 µg/m³": "Días de {year} con el ozono por encima de 120 µg/m³",
    "Days in {year} when ozone went above 120 µg/m³ for 8 hours. The EU allows {now} a year today "
    "and {then} from 2030, averaged over three years.":
        "Días de {year} en que el ozono superó los 120 µg/m³ durante 8 horas. La UE permite {now} "
        "al año hoy y {then} a partir de 2030, de media en tres años.",
    "The EU allows {now} a year today and {then} from 2030, averaged over three years.":
        "La UE permite {now} al año hoy y {then} a partir de 2030, de media en tres años.",
    "<strong>{n} of {total}</strong> neighbourhoods had more than {now}.":
        "<strong>{n} de {total}</strong> barrios tuvieron más de {now}.",
    "Ozone is highest away from traffic, because exhaust fumes destroy it.":
        "El ozono es más alto lejos del tráfico, porque los gases de los coches lo destruyen.",
    "EU maximum today": "Máximo actual de la UE",

    # --- the map: how it is made ------------------------------------------------------------------
    "Pollutant": "Contaminante",
    "Method": "Método",
    "Typical error, µg/m³": "Error típico, µg/m³",
    "(used)": "(el que se usa)",
    "Position and nearby traffic": "Posición y tráfico cercano",
    "Position in the city": "Posición en la ciudad",
    "Worked out from NO₂": "Calculado a partir del NO₂",
    "There are far fewer stations than neighbourhoods: {no2} measure NO₂, {pm10} PM10, {o3} ozone, "
    "{pm25} PM2.5 and {so2} SO₂. To choose how to fill the gaps, each station was hidden in turn and "
    "predicted from the others. A method is used only if it beats giving every neighbourhood the "
    "city's average.":
        "Hay muchas menos estaciones que barrios: {no2} miden NO₂, {pm10} PM10, {o3} ozono, "
        "{pm25} PM2.5 y {so2} SO₂. Para elegir cómo rellenar los huecos, se ocultó cada estación "
        "por turnos y se predijo a partir de las demás. Un método solo se usa si acierta más que dar a todos "
        "los barrios la media de la ciudad.",
    "<strong>NO₂</strong> follows its position in the city and the traffic counted within about "
    "250 metres, from the city's 4,600 traffic sensors.":
        "<strong>El NO₂</strong> depende de la posición en la ciudad y del tráfico contado a unos "
        "250 metros, según los 4600 sensores de tráfico del Ayuntamiento.",
    "<strong>Ozone</strong> is worked out from NO₂: exhaust fumes destroy ozone, so it is low "
    "where NO₂ is high. The two together change smoothly across the city; taking each "
    "neighbourhood's NO₂ away leaves its ozone.":
        "<strong>El ozono</strong> se calcula a partir del NO₂: los gases de los coches destruyen "
        "el ozono, así que es bajo donde el NO₂ es alto. La suma de los dos cambia poco a poco por "
        "la ciudad; al restarle el NO₂ de cada barrio queda su ozono.",
    "<strong>PM10 and PM2.5</strong> get one value for the whole city, because no method placed "
    "them better than the average.":
        "<strong>Las PM10 y PM2.5</strong> llevan un solo valor para toda la ciudad, porque ningún "
        "método las situó mejor que la media.",
    "<strong>SO₂</strong> gets one value too. The stations that measure it are now too few to test a "
    "method; while ten did, until 2020, the average placed it best. Its range comes from those "
    "years.":
        "<strong>El SO₂</strong> también lleva un solo valor. Las estaciones que lo miden ya son muy "
        "pocas para probar un método; mientras lo midieron diez, hasta 2020, la media fue lo que "
        "mejor lo situó. Su margen sale de aquellos años.",
    "<strong>The rating</strong> is the European Air Quality Index: each pollutant has its own "
    "thresholds, set by its health risk, and the worst one counts. The index is made for hourly "
    "readings. For a whole day we apply it to the 24-hour average, and for ozone to the highest "
    "8-hour average. Spain's own index uses looser thresholds, so it can look better than this "
    "one.":
        "<strong>La calificación</strong> es el Índice Europeo de Calidad del Aire: cada "
        "contaminante tiene sus propios umbrales, según su riesgo para la salud, y cuenta el peor. "
        "El índice está pensado para lecturas horarias. Para un día entero lo aplicamos a la media "
        "de 24 horas y, en el ozono, a la media más alta de 8 horas. El índice nacional español "
        "usa umbrales más laxos, así que puede salir mejor que este.",
    "<strong>The forecasts</strong> come from a model per pollutant, tested on {first} to {last}. "
    "For today they were off by {o3} µg/m³ for ozone, {pm10} for PM10, {pm25} for PM2.5 and {so2} "
    "for SO₂: on average {skill} closer than \"same as yesterday\". Saharan dust is a blind spot: "
    "the model only sees it once it has arrived.":
        "<strong>Las previsiones</strong> vienen de un modelo por contaminante, probado con los "
        "años {first} a {last}. Para el mismo día fallaron de media {o3} µg/m³ en ozono, {pm10} en "
        "PM10, {pm25} en PM2.5 y {so2} en SO₂: de media, un {skill} menos que «igual que ayer». "
        "El polvo del Sáhara es un punto ciego: el modelo solo lo ve cuando ya ha llegado.",
    "Average error on stations the method couldn't see, over {n} days since 2024.":
        "Error medio en estaciones que el método no veía, en {n} días desde 2024.",
}
